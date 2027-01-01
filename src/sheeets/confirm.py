"""Each bar of the file held against what a drawn page draws in it.

The list of doubts is only worth having if it is read, and on a page where
the second engine reads badly most of what the two differ on is right in the
file.  Where the page is drawn and not scanned (`vector`) there is a better
witness than either engine: the drawing itself says where every notehead,
stem, beam, flag, dot, accidental and rest stands.  This module reads a bar
from that alone and says one of three things of the file's bar:

- **confirmed** (`AGREES`): every sign drawn in the bar is a sign of the
  file's bar and every note and rest of the file is drawn: the same heads on
  the same lines in the same order, over the same stems, with the same
  values, accidentals and clef, and they fill the metre;
- **differs** (`DIFFERS`): the drawing was read whole and the file's bar is
  another, and what is different is said;
- **not checked** (`UNCHECKED`): something in the bar is not certain.  This is
  the answer wherever there is any doubt at all, because a wrong bar that is
  confirmed is a wrong bar nobody looks at again.

What is not assumed.  No table of fonts is kept: a character is what the
first engine's detector calls its sightings over the whole piece (`learn`),
never what it called the one in this bar, so a head the engine misread here
is still the head its character is elsewhere.  Nothing in a bar may be left
over: a character without a name, a stem with no head, an accidental with no
note, a number over the notes that counts no tuplet, each makes the bar not
checked.

What is not looked at at all: ties, slurs, articulations, dynamics, words,
and the shape of a head (`drawn` writes that).  So only doubts about which
notes a bar holds and how long they are can be answered from here
(`settle`).

Pure functions over a tree, the pages' layers and the detector's boxes.
"""

from __future__ import annotations

import bisect
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field, replace
from fractions import Fraction
from typing import Mapping, Sequence
from xml.etree import ElementTree as ET

from . import accidental_ink, drawn, frame, rhythm, ruled, stems, vector, witness

AGREES, DIFFERS, UNCHECKED = "agrees", "differs", "unchecked"
RESOLVED = "the original's own drawing agrees with the reading"

Key = tuple[str, int]
_LETTERS = "CDEFGAB"
_SHARPS, _FLATS = "FCGDAEB", "BEADGCF"
# The height (an octave is seven) of the middle line under a clef.
_MIDDLE = {"G2": 4 * 7 + 6, "percussion": 4 * 7 + 6, "F4": 3 * 7 + 1, "F3": 3 * 7 + 3,
           "C3": 4 * 7, "C4": 3 * 7 + 5, "C1": 4 * 7 + 4, "C2": 4 * 7 + 2, "G1": 5 * 7 + 1}
# A clef with a small 8 or 15 at it, as the detector names it and as it is called here:
# what is written under it sounds so many octaves off.
_OCTAVE_CLEFS = {"G2_8a": "G2+1", "G2_15a": "G2+2", "G2_8b": "G2-1", "F4_8b": "F4-1", "F4_8a": "F4+1"}
_MIDDLE.update({name: _MIDDLE[name[:2]] + 7 * int(name[2:]) for name in _OCTAVE_CLEFS.values()})
_OCTAVES = ("8", "15", "22")
_ONE_LINE = 4 * 7 + 2                       # E4, where `one_line` writes the one line
_ALTER = {"sharp": 1, "flat": -1, "natural": 0, "dsharp": 2, "dflat": -2}
#: Of the size of the page's heads: a small head, a grace note's or another player's.
_CUE = 0.85
_VALUES = ("quarter", "eighth", "16th", "32nd", "64th", "128th")
# Signs that change what a bar sounds and are not read here.
_CHANGES = ("octave", "multiRpt", "fTrem", "gliss")
# The sign that repeats the bar before it: alone in its bar, and beside notes
# of the bar's own (a drum part's cymbal over a groove that goes on).
AGAIN = "a sign that repeats the bar before"
AMONG = "a sign that repeats the bar before, beside notes of the bar's own"
# Signs that say nothing of a bar's notes or values.
_HARMLESS = ("artic", "dynam", "fermata", "hairpin", "trill", "mordent", "turn", "breath",
             "caesura", "arpeg", "pedal", "ending", "repeatMark", "curve", "spanEnd", "beam",
             "barLine", "multiRest", "tuplet")
# What a character a head stands for may be called.
_HEADS = ("black", "half", "whole", "either")


# ------------------------------------------------------- what a character is

@dataclass
class Signs:
    """`names` says what each character is: `black`, `half`, `whole`,
    `rest_...`, `accid_...`, `clef_...`, `flag`, `dot`, `stroke` (one of a roll's
    strokes), `time`, `number`, `changes` or `harmless`.  `flags` is how many times a flag halves the
    value.  `fonts` are the fonts whose heads stand on the staves; `size` the
    height of an ordinary head's font."""

    names: dict[Key, str] = field(default_factory=dict)
    flags: dict[Key, int] = field(default_factory=dict)
    fonts: set[str] = field(default_factory=set)
    size: float = 0.0
    digits: dict[Key, int] = field(default_factory=dict)
    number_size: float = 0.0                                   # the font of a tuplet's number
    strokes: dict[Key, int] = field(default_factory=dict)      # how many strokes of a roll it is
    # A head the detector calls by two values (`either`): which, of black,
    # half and whole; its stem, beams and the metre say which it is each time.
    kinds: dict[Key, frozenset] = field(default_factory=dict)
    # The sorts of sign the detector boxed each character as, and how often.
    boxed: dict[Key, Counter] = field(default_factory=dict)


def _sort(name: str) -> str:
    """The sort of sign a detection's class is, for the vote."""
    if name.startswith("note_"):
        return "head"
    if name == "mRest_measure":
        return "rest_whole"
    if re.match(r"keySig_\d+[fs]$", name):
        return "accid_flat" if name.endswith("f") else "accid_sharp"
    if name.startswith("dots") or name == "artic_stacc":
        return "dot"
    if name.startswith("meterSig"):
        return "time"
    if name == "tupletNum" or re.match(r"tuplet_\d+$", name):
        return "number"
    if name.startswith(("rest_", "accid_", "clef_")) or name == "flag":
        return name
    if name.startswith("mRpt"):
        return "again"
    if name.startswith(_CHANGES):
        return "changes"
    if name.startswith(_HARMLESS):
        return "harmless"
    return name


def _over(mark: vector.Glyph, boxes, wide: bool = False) -> str | None:
    """The class of the smallest box a character's pen stands in; with
    `wide`, where it is in none, of the one its middle stands in (a percussion
    clef is drawn well right of its pen) or that hangs under it (a bar's
    rest)."""
    import numpy as np

    names, array, areas = boxes
    slack = 0.08 * mark.size
    level = (array[:, 1] - slack <= mark.y) & (mark.y <= array[:, 3] + slack)
    beside = (array[:, 0] - slack <= mark.x) & (mark.x <= array[:, 2])
    inside = np.nonzero(beside & level)[0]
    if wide and not len(inside):
        middle = (mark.x + mark.right) / 2
        over = (array[:, 0] <= middle) & (middle <= array[:, 2])
        inside = np.nonzero(over & level)[0]
        if not len(inside):
            hanging = (beside | over) & (array[:, 1] - 0.25 * mark.size <= mark.y) \
                & (mark.y <= array[:, 3] + 0.25 * mark.size)
            inside = [k for k in np.nonzero(hanging)[0]
                      if names[k].startswith(("mRest", "rest"))]
    return names[min(inside, key=lambda k: areas[k])] if len(inside) else None


def _arrays(found: Sequence[tuple[str, Sequence[float]]]):
    import numpy as np

    kept = [(name, box) for name, box in found if not name.startswith(vector.HOLDERS)]
    if not kept:
        return None
    array = np.array([list(box) for _name, box in kept], dtype=float).reshape(-1, 4)
    return ([name for name, _box in kept], array,
            (array[:, 2] - array[:, 0]) * (array[:, 3] - array[:, 1]))


LEAST, PURE, SEEN = 3, 0.8, 0.2


def _digits_of_time(layers: Mapping[int, vector.Layer], known: Mapping[Key, int],
                    signs: Signs) -> None:
    """Name the characters that are digits of time signatures (`ruled.digits`,
    which names them by their code as text) where the vote did not."""
    for layer in layers.values():
        at = {(round(g.x, 1), round(g.y, 1)): g.key for g in layer.glyphs if g.key in known}
        for mark in layer.marks:
            if mark.key not in signs.names and (round(mark.x, 1), round(mark.y, 1)) in at:
                signs.names[mark.key] = "time"


def _strokes(layers: Mapping[int, vector.Layer], signs: Signs) -> None:
    """Name the character of a roll's stroke: the detector has no word for
    one, and nearly every one of them lies across a stem or over a whole
    note's head.  Its pen stands at its left or on the stem, and one
    character can be all three strokes: its outline is as many pieces."""
    seen: dict[Key, list[int]] = defaultdict(lambda: [0, 0, 0])
    for layer in layers.values():
        upright = ruled._upright(layer)
        wholes = [m for m in layer.marks if signs.names.get(m.key) == "whole"
                  or "whole" in signs.kinds.get(m.key, ())]
        alike: dict[Key, list[vector.Glyph]] = defaultdict(list)
        for mark in layer.marks:
            alike[mark.key].append(mark)
        for mark in layer.marks:
            if mark.key in signs.names:
                continue
            middle, near = (mark.x + mark.right) / 2, 0.05 * mark.size
            on = any(min(abs(s.x0 - middle), abs(s.x0 - mark.x)) <= near
                     and s.length <= 2 * mark.size
                     and s.y0 - near <= mark.y <= s.y1 + near for s in upright) \
                or any(h.x <= middle <= h.right and abs(h.y - mark.y) <= 1.5 * mark.size
                       for h in wholes)
            stacked = on and mark.font not in signs.fonts and any(
                o is not mark and abs(o.x - mark.x) <= 0.1 * mark.size
                and 0.05 * mark.size <= abs(o.y - mark.y) <= 0.6 * mark.size for o in alike[mark.key])
            seen[mark.key][0] += on
            seen[mark.key][1] += 1
            seen[mark.key][2] += stacked
    pieces = {m.key: m.outline.count("M") for layer in layers.values() for m in layer.marks}
    for key, (on, total, stacked) in seen.items():
        # In a font that draws no heads, only strokes drawn one over another on
        # their stem: three characters for a roll's three strokes stopped 22
        # bars of a timpani part (2026-12-09), and a lone one may be a flag.
        if key[0] not in signs.fonts and (stacked < PURE * total or any(
                not sort.startswith(("flag", "harmless")) for sort in signs.boxed.get(key, ()))):
            continue
        if total >= LEAST and on >= 0.9 * total:
            signs.names[key] = "stroke"
            signs.strokes[key] = min(max(1, pieces.get(key, 1)), 5)


def learn(layers: Mapping[int, vector.Layer],
          boxes: Mapping[int, Sequence[tuple[str, Sequence[float]]]],
          known: Mapping[Key, int] | None = None) -> Signs:
    """What each character of the piece is, by what the detector called it
    everywhere it stands: at least three sightings, four in five of one sort."""
    known = ruled.digits(layers, boxes) if known is None else known
    votes: dict[Key, Counter] = {}
    for wide in (False, True):              # the wider look only for what the first did not see
        round_: dict[Key, Counter] = defaultdict(Counter)
        for page, layer in layers.items():
            arrays = _arrays(boxes.get(page) or ())
            if arrays is None:
                continue
            for mark in layer.marks:
                if mark.key not in votes:
                    round_[mark.key][_over(mark, arrays, wide)] += 1
        votes.update({key: counted for key, counted in round_.items()
                      if wide or sum(counted.values()) - counted[None] >= SEEN * sum(
                          counted.values())})
    signs = Signs()
    for key, counted in votes.items():
        unseen = counted.pop(None, 0)
        sorts: Counter = Counter()
        for name, n in counted.items():
            sorts[_sort(name)] += n
        signs.boxed[key] = Counter(sorts)
        total = sum(sorts.values())
        if sorts.get("dot") and sorts["dot"] + sorts["harmless"] >= PURE * total:
            sorts = Counter({"dot": total})        # the dots of a repeat sign, a staccato
        # Two thick strokes side by side are a percussion clef, and the detector
        # takes them for a double barline: at five of one part's six line
        # heads (2027-01-01), and no bar of the part was held against its
        # drawing.  Where it saw the clef in them once they are the clef.
        if counted["clef_perc"] and counted["clef_perc"] + sum(
                n for name, n in counted.items() if name.startswith("barLine")) == total:
            sorts = Counter({"clef_perc": total})
        # A key signature's box holds every accidental drawn in it, the
        # naturals that cancel the old key too: its votes go to the accidental
        # the character's own boxes call it, where they call it one.  A natural
        # boxed 8 times as one and 3 times inside a signature of flats had no
        # name, and stopped 10 bars of a part (2026-12-09).
        signature = sum(n for name, n in counted.items() if name.startswith("keySig"))
        if signature and signature < total:
            own = Counter()
            for name, n in counted.items():
                if not name.startswith("keySig"):
                    own[_sort(name)] += n
            best, n = own.most_common(1)[0]
            if best.startswith("accid_") and n >= PURE * sum(own.values()):
                sorts = Counter({best: n + signature, **{k: v for k, v in own.items() if k != best}})
        if not total:
            continue
        sort, n = sorts.most_common(1)[0]
        if n < LEAST or n < PURE * total or n < SEEN * (total + unseen):
            continue
        if sort == "head":
            heads = sum(v for name, v in counted.items() if name.startswith("note_"))
            half, whole = counted["note_half"], counted["note_whole"]
            if half >= PURE * heads:
                sort = "half"
            elif whole >= PURE * heads:
                sort = "whole"
            elif half + whole <= 0.1 * heads:
                sort = "black"
            else:
                # One character for heads of two values: a notation program's
                # cross head drawn alike for a half note and a quarter (the
                # detector called one 38 times half, 33 black), or for a whole
                # note and a half.  Each sighting is told by its stem, its beams
                # and the metre (`_stems`, `read_bar`, `one_value`).
                kinds = frozenset(kind for kind, n in (
                    ("black", heads - half - whole), ("half", half), ("whole", whole))
                    if n >= SEEN * heads)
                if len(kinds) < 2:
                    continue
                sort = "either"
                signs.kinds[key] = kinds
        signs.names[key] = sort
    _font_names(layers, votes, signs)
    _smufl(layers, signs)
    _sonata(layers, signs)
    sizes: Counter = Counter()
    by_font: Counter = Counter()
    for layer in layers.values():
        for mark in layer.marks:
            if signs.names.get(mark.key) in _HEADS:
                sizes[round(mark.size, 1)] += 1
                by_font[mark.font] += 1
    if sizes:
        signs.size = sizes.most_common(1)[0][0]
        most = max(by_font.values())
        signs.fonts = {font for font, n in by_font.items() if n >= 0.05 * most}
        signs.fonts |= {key[0] for key, name in signs.names.items()
                        if name.startswith(("rest_", "accid_", "flag", "dot"))}
    # The number of a line's first bar, printed on top of its clef, stands in
    # the clef's box: 0, 7 and 9 were treble clefs in a whole piece that way.
    for key in [k for k, name in signs.names.items() if name.startswith("clef_")
                and k[0] not in by_font and 48 <= k[1] <= 57]:
        del signs.names[key]
    _digits_of_time(layers, known, signs)
    _strokes(layers, signs)
    _same_shapes(layers, signs)
    _chains(layers, signs)
    # A number printed in a font of text is its own code.
    for key, name in signs.names.items():
        if name == "number" and 48 <= key[1] <= 57:
            signs.digits[key] = key[1] - 48
    # A number no reading saw, of the same letters as one that it did ("6" over
    # two bars of a piece whose others are all 3).
    for layer in layers.values():
        for mark in layer.marks:
            if mark.key not in signs.digits and 49 <= mark.code <= 57 and any(
                    key[0] == mark.font and key[1] == 48 + signs.digits[key] and name == "number"
                    for key, name in signs.names.items() if key in signs.digits):
                signs.digits[mark.key], signs.names[mark.key] = mark.code - 48, "number"
    heights = sorted(mark.size for page, layer in layers.items()
                     for arrays in [_arrays(boxes.get(page) or ())] if arrays is not None
                     for mark in layer.marks if mark.key in signs.digits
                     and _sort(_over(mark, arrays) or "") == "number")
    if heights:
        signs.number_size = heights[len(heights) // 2]
    return signs


# The sort of sign a music font's own name for a glyph says it is (`vector`'s
# `Glyph.name`): LilyPond's names and the standard (SMuFL) ones, for the signs
# a bar is read from.  Anything else the font names is not looked up.
_GLYPHS = [(re.compile(p), sort) for p, sort in (
    (r"noteheads\.[sud]2", "black"), (r"noteheads\.[sud]1", "half"), (r"noteheads\.[sud]0", "whole"),
    (r"noteheadBlack$", "black"), (r"noteheadHalf$", "half"), (r"noteheadWhole$", "whole"),
    (r"rests\.0o?$", "rest_whole"), (r"rests\.1o?$", "rest_half"), (r"rests\.2$", "rest_quarter"),
    (r"rests\.3$", "rest_eighth"), (r"rests\.4$", "rest_16th"), (r"rests\.5$", "rest_32nd"),
    (r"rests\.6$", "rest_64th"),
    (r"restWhole$", "rest_whole"), (r"restHalf$", "rest_half"), (r"restQuarter$", "rest_quarter"),
    (r"rest8th$", "rest_eighth"), (r"rest16th$", "rest_16th"), (r"rest32nd$", "rest_32nd"),
    (r"rest64th$", "rest_64th"),
    (r"dots\.dot$", "dot"), (r"augmentationDot$", "dot"),
    (r"accidentals\.sharp$", "accid_sharp"), (r"accidentals\.flat$", "accid_flat"),
    (r"accidentals\.natural$", "accid_natural"),
    (r"accidentalSharp$", "accid_sharp"), (r"accidentalFlat$", "accid_flat"),
    (r"accidentalNatural$", "accid_natural"),
)]


def _glyph_sort(name: str) -> str | None:
    return next((sort for pattern, sort in _GLYPHS if pattern.match(name)), None)


def _font_names(layers: Mapping[int, vector.Layer], votes: Mapping[Key, Counter], signs: Signs) -> None:
    """Name a character the vote left unnamed only because it is seen too
    seldom, by the name its font gives it, where the detector boxed it at
    least once and every box it stands in is that sort of sign.  A half rest
    seen twice and a quarter rest seen once stopped two bars of an engraved
    vibraphone piece being read; a dot seen once, a snare piece's.  The font
    alone is not enough: nothing is named that the detector never saw.  A digit
    of a text font is a tuplet's number where every box it stands in is one
    (a 6 printed once)."""
    def detected(name: str) -> str:
        if name.startswith("note_"):
            return {"note_half": "half", "note_whole": "whole"}.get(name, "black")
        return _sort(name)

    names: dict[Key, set[str]] = defaultdict(set)
    for layer in layers.values():
        for mark in layer.marks:
            names[mark.key].add(mark.name)
    music = {key[0] for key, name in signs.names.items() if name in _HEADS}
    for key, counted in votes.items():
        seen = {detected(name) for name, n in counted.items() if name is not None and n}
        if key in signs.names or not seen:
            continue
        mine = names.get(key, set())
        sort = _glyph_sort(next(iter(mine))) if len(mine) == 1 else None
        if sort is None and 48 <= key[1] <= 57 and key[0] not in music:
            sort = "number"
        if sort is not None and seen == {sort}:
            signs.names[key] = sort


# The standard music font layout (SMuFL), which Finale's newer Maestro,
# Bravura, Leland and Petaluma follow: the code of a character says what it
# is, whatever the font calls it.  Checked against Verovio's own Bravura table.
_SMUFL = {
    0xE050: "clef_G2", 0xE062: "clef_F4", 0xE069: "clef_perc",
    0xE0A2: "whole", 0xE0A3: "half", 0xE0A4: "black", 0xE0A9: "black",
    0xE1E7: "dot",
    0xE240: "flag", 0xE241: "flag", 0xE242: "flag", 0xE243: "flag", 0xE244: "flag", 0xE245: "flag",
    0xE220: "stroke", 0xE221: "stroke", 0xE222: "stroke", 0xE223: "stroke", 0xE224: "stroke",
    0xE260: "accid_flat", 0xE261: "accid_natural", 0xE262: "accid_sharp",
    0xE4E3: "rest_whole", 0xE4E4: "rest_half", 0xE4E5: "rest_quarter", 0xE4E6: "rest_eighth",
    0xE4E7: "rest_16th", 0xE4E8: "rest_32nd", 0xE4E9: "rest_64th",
    0xE4C0: "harmless", 0xE4C1: "harmless", 0xE4CE: "harmless",
}
_SMUFL_FLAGS = {0xE240: 1, 0xE241: 1, 0xE242: 2, 0xE243: 2, 0xE244: 3, 0xE245: 3}
_SMUFL_FONTS = re.compile(r"(FinaleMaestro|FinaleBroadway|Bravura|Leland|Petaluma|Leipzig|Gootville)(-?Regular)?$")
_SMUFL_STROKES = {0xE220: 1, 0xE221: 2, 0xE222: 3, 0xE223: 4, 0xE224: 5}


def _smufl(layers: Mapping[int, vector.Layer], signs: Signs) -> None:
    """Name a character nobody named by its code, in a font whose characters
    the vote did name are what the standard layout says they are (at least
    three, four in five).  The detector must have boxed it at least once as
    that sort of sign; a roll's stroke and a fermata need not be, since it
    has no word for one and the other says nothing of the notes.  A Finale
    part's treble clef, quarter rest and naturals, each seen once or twice,
    stopped 20 bars of five pieces and the bars after them on their lines
    (2026-12-09)."""
    named: dict[str, list[bool]] = defaultdict(list)
    for key, name in signs.names.items():
        if key[1] in _SMUFL:
            named[key[0]].append(_SMUFL[key[1]] == name
                                 or name == "either" and _SMUFL[key[1]] in signs.kinds.get(key, ()))
    fonts = {font for font, agree in named.items()
             if (len(agree) >= LEAST or _SMUFL_FONTS.match(font)) and sum(agree) >= PURE * len(agree)}
    if not fonts:
        return
    for layer in layers.values():
        for mark in layer.marks:
            key = mark.key
            if key in signs.names or key[0] not in fonts or key[1] not in _SMUFL:
                continue
            sort = _SMUFL[key[1]]
            boxed = signs.boxed.get(key, Counter())
            if sort not in ("stroke", "harmless") and (
                    "head" if sort in ("black", "half", "whole") else sort) not in boxed:
                continue
            signs.names[key] = sort
            if key[1] in _SMUFL_FLAGS:
                signs.flags[key] = _SMUFL_FLAGS[key[1]]
            if key[1] in _SMUFL_STROKES:
                signs.strokes[key] = _SMUFL_STROKES[key[1]]


# The layout of the first music font, Sonata, which the older fonts of
# Sibelius and Finale keep (Opus, Helsinki, Inkpen, Maestro, Jazz, and the
# nameless copies a browser prints): by the byte a character has on a Mac.
# From what the vote calls each in the drawn pieces: 33 characters, the same
# in every font that has them (2027-01-01).
_SONATA = {
    0x23: "accid_sharp", 0x62: "accid_flat", 0x6E: "accid_natural",
    0x26: "clef_G2", 0x3F: "clef_F4", 0x2F: "clef_perc", 0xD6: "clef_perc",
    0x43: "time", 0x63: "time", 0xC7: "changes",
    0xCF: "black", 0xFA: "half", 0x77: "whole", 0xC0: "black",
    0xB7: "rest_whole", 0xEE: "rest_half", 0xCE: "rest_quarter", 0xE4: "rest_eighth", 0xC5: "rest_16th",
    0x2E: "dot", 0xD4: "again", 0x3E: "harmless", 0x55: "harmless",
    0x5E: "harmless", 0x2D: "harmless", 0x21: "stroke", 0x40: "stroke", 0xBE: "stroke",
    0x6A: "flag", 0x4A: "flag", 0x72: "flag", 0x52: "flag",
}
_SONATA_FLAGS = {0x6A: 1, 0x4A: 1, 0x72: 2, 0x52: 2}
# Their second fonts, for the signs there was no room for, have a layout of their own.
_SPECIAL = {0xAA: "dot", 0xBE: "stroke", 0x3C: "harmless", 0x3E: "harmless"}      # the brackets of a "(b)" too
_SONATA_STROKES = {0x21: 1, 0x40: 2, 0xBE: 3}
_SONATA_FONTS = ruled.OLD_FONTS


_mac = ruled.mac_byte


def _sonata(layers: Mapping[int, vector.Layer], signs: Signs) -> None:
    """As `_smufl`, for the older layout: in a font known by its name, or
    whose characters the vote named are what the layout says, and none of it
    against.  Every box a character stands in must be that sort of sign; one
    that was never boxed is named only in a font the vote has proven (the
    detector saw none of a small line's rests).  A character seen too seldom for the vote
    stopped about 60 bars of 25 pieces, and the line after it."""
    def table(font: str) -> dict[int, str]:
        return _SPECIAL if "Special" in font else _SONATA

    named: dict[str, list[bool]] = defaultdict(list)
    for key, name in signs.names.items():
        sort = table(key[0]).get(_mac(key[1]) or 0)
        if sort:
            named[key[0]].append(sort == name or name == "either" and sort in signs.kinds.get(key, ()))
    for key in {*signs.boxed, *(mark.key for layer in layers.values() for mark in layer.marks)}:
        agree, boxed = named.get(key[0], []), signs.boxed.get(key) or {}
        proven = len(agree) >= LEAST
        if key in signs.names or not boxed and not proven or sum(agree) < PURE * len(agree) \
                or not _SONATA_FONTS.match(key[0]) and not proven:
            continue
        byte = _mac(key[1]) or 0
        sort = table(key[0]).get(byte)
        called = "head" if sort in ("black", "half", "whole") else sort
        bracket = "Special" in key[0] and sort == "harmless"
        if sort is None or any(n and name != called and not (sort in ("stroke", "dot") and name == "harmless")
                               and not (bracket and name.startswith("accid_")) for name, n in boxed.items()):
            continue
        signs.names[key] = sort
        if sort == "stroke" and "Special" not in key[0]:
            signs.strokes[key] = _SONATA_STROKES[byte]
        if byte in _SONATA_FLAGS and sort == "flag":
            signs.flags[key] = _SONATA_FLAGS[byte]


_PATH = re.compile(r"[MLHVCSQTAZmlhvcsqtaz]|-?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")
_PAIRS = {"M": 2, "L": 2, "C": 2, "S": 2, "Q": 2, "T": 2}


def _pieces(outline: str) -> list[str]:
    """A character's outline as its pieces (one per `M`), each moved so its
    own box starts at nought: where on the page and in the font a shape was
    put no longer counts, only the shape.  Absolute commands only, as the
    library writes them."""
    out = []
    for piece in re.split(r"(?=M)", outline):
        tokens = _PATH.findall(piece)
        if not tokens or any(t in "mlhvcsqtaz" for t in tokens if t.isalpha()):
            continue
        command, numbers = "", []          # (value, is x)
        for token in tokens:
            if token.isalpha():
                command, at = token, 0
                numbers.append((token, None))
                continue
            x = (at % 2 == 0) if command in _PAIRS else command == "H"
            numbers.append((float(token), x))
            at += 1
        xs = [v for v, x in numbers if x is True]
        ys = [v for v, x in numbers if x is False]
        if not xs or not ys:
            continue
        dx, dy = min(xs), min(ys)
        out.append(" ".join(v if x is None else f"{(v - (dx if x else dy)):.2f}"
                            for v, x in numbers))
    return out


def _same_shapes(layers: Mapping[int, vector.Layer], signs: Signs) -> None:
    """Name a character nobody named by its shape, where the shape is one
    already named.  A font cut down page by page draws one sign as several
    characters whose outlines differ only in where they start: a staccato's
    dot over a note and under one, seen twice and so never voted on, stopped
    a real part's bars being read whole (2026-12-05).  Three cases:

    * the whole shape is a named character's: its name;
    * every piece is a piece of a roll's stroke character: a stroke, of as
      many strokes as pieces;
    * it holds every piece of one named accidental and two pieces more (the
      brackets of a cautionary accidental): that accidental.  A character
      that is then one of those brackets alone is harmless.
    """
    shapes: dict[Key, list[str]] = {}
    for layer in layers.values():
        for mark in layer.marks:
            if mark.outline and mark.key not in shapes:
                shapes[mark.key] = _pieces(mark.outline)
    named = {key: shapes[key] for key in signs.names if shapes.get(key)}
    whole = {}
    for key, pieces in named.items():
        whole.setdefault((key[0], tuple(pieces)), key)
    stroke = {p for key, pieces in named.items() if signs.names[key] == "stroke" for p in pieces}
    brackets: set[tuple[str, str]] = set()
    found: dict[Key, Key | str] = {}
    for key, pieces in shapes.items():
        if key in signs.names or not pieces:
            continue
        same = whole.get((key[0], tuple(pieces)))
        if same is not None:
            found[key] = same
            continue
        if all(p in stroke for p in pieces):
            found[key] = "stroke"
            continue
        for other, theirs in named.items():
            if other[0] != key[0] or not signs.names[other].startswith("accid_"):
                continue
            rest = list(pieces)
            if all(p in rest and not rest.remove(p) for p in theirs) and len(rest) == 2:
                found[key] = other
                brackets.update((key[0], p) for p in rest)
                break
    for key, what in found.items():
        if what == "stroke":
            signs.names[key] = "stroke"
            signs.strokes[key] = min(len(shapes[key]), 5)
            continue
        signs.names[key] = signs.names[what]
        for table in (signs.flags, signs.strokes, signs.digits):
            if what in table:
                table[key] = table[what]
    # A cautionary accidental drawn as one character with its brackets: two
    # characters nobody named that share the same two tall, thin pieces and
    # differ in the rest ("(#)" and "(n)" of a real part, 2026-12-05).  It only
    # says again what the note already is, so it changes nothing read.
    curved = {key: {p for p in pieces if _thin(p) and " C " in p}
              for key, pieces in shapes.items() if key not in signs.names}
    shared = Counter(p for ends in curved.values() for p in ends)
    for key, ends in curved.items():
        if len(ends) == 2 and len(shapes[key]) > 2 and any(shared[p] >= 2 for p in ends):
            brackets.update((key[0], p) for p in ends)
            signs.names[key] = "harmless"
    for key, pieces in shapes.items():
        if key not in signs.names and len(pieces) == 1 and (key[0], pieces[0]) in brackets:
            signs.names[key] = "harmless"


#: Copies of one character, each set where the one before ends, that make one line.
_CHAIN = 3


def _chains(layers: Mapping[int, vector.Layer], signs: Signs) -> None:
    """Name as harmless a character nobody named that is nearly always one
    link of a chain of its own copies, each drawn where the one before it
    ends: the wavy line of a glissando or of an aleatoric box, which a font
    draws as a row of one short wave.  It says nothing of which notes are
    played or how long; nameless, it stopped 15 bars of a percussion part
    (2026-12-09).  A digit is never one: "111" is a number."""
    links: Counter = Counter()
    seen: Counter = Counter()
    for layer in layers.values():
        mine: dict[Key, list[vector.Glyph]] = defaultdict(list)
        for mark in layer.marks:
            if mark.key not in signs.names and mark.key not in signs.digits \
                    and not (mark.code < 128 and chr(mark.code).isdigit()) and mark.right > mark.x:
                mine[mark.key].append(mark)
        for key, marks in mine.items():
            seen[key] += len(marks)
            marks.sort(key=lambda m: m.x)
            xs = [m.x for m in marks]
            after = {}
            for k, a in enumerate(marks):
                slack = 0.25 * (a.right - a.x)
                lo, hi = bisect.bisect_left(xs, a.right - slack), bisect.bisect_right(xs, a.right + slack)
                after[k] = [j for j in range(lo, hi) if abs(marks[j].y - a.y) <= 0.5 * a.size]
            joined = {k: set(js) for k, js in after.items()}
            for k, js in after.items():
                for j in js:
                    joined[j].add(k)
            left = set(range(len(marks)))
            while left:                     # each chain, and how many links it has
                todo, chain = [left.pop()], set()
                while todo:
                    k = todo.pop()
                    chain.add(k)
                    todo += [j for j in joined[k] if j in left]
                    left -= joined[k]
                links[key] += len(chain) if len(chain) >= _CHAIN else 0
    for key, n in seen.items():
        if n >= LEAST and links[key] >= PURE * n:
            signs.names[key] = "harmless"


def _thin(piece: str) -> bool:
    """A piece at least three times as tall as it is wide; curved, a bracket."""
    tokens = piece.split()
    numbers, command, at = [], "", 0
    for token in tokens:
        if token.isalpha():
            command, at = token, 0
            continue
        x = (at % 2 == 0) if command in _PAIRS else command == "H"
        numbers.append((float(token), x))
        at += 1
    width = max((v for v, x in numbers if x), default=0.0)
    height = max((v for v, x in numbers if not x), default=0.0)
    return width > 0 and height >= 3 * width


# ------------------------------------------------------------- a bar as drawn

class Unsure(Exception):
    """Something in the bar is not certain; the message says what."""


@dataclass
class Head:
    mark: vector.Glyph
    place: int                              # steps above the middle line
    kind: str                               # black, half, whole
    small: bool
    accidental: int | None = None
    alter: int | None = None                # what it sounds, with the key and the bar's accidentals
    dots: int = 0
    clef: str = ""
    kinds: frozenset = frozenset()          # of an `either` head: what it may be

    @property
    def x(self) -> float:
        return (self.mark.x + self.mark.right) / 2


@dataclass
class Stem:
    x: float
    top: float
    bottom: float
    heads: list[Head] = field(default_factory=list)
    up: bool = True
    beams: int = 0
    strokes: int = 0
    slabs: list[int] = field(default_factory=list)      # which drawn beams cross it, from its end inwards

    @property
    def tip(self) -> float:
        return self.top if self.up else self.bottom


@dataclass
class Event:
    """What stands at one place: the heads of one stem, or a rest."""

    x: float
    rest: bool
    value: str
    dots: int = 0
    heads: list[Head] = field(default_factory=list)
    strokes: int = 0
    small: bool = False
    at: float = 0.0                         # its stem, or its own middle
    y: float | None = None                  # how high a rest stands
    stem: Stem | None = None
    choices: tuple[str, ...] = ()           # the values its head may have, until the metre says (`one_value`)

    @property
    def length(self) -> Fraction:
        return frame._QUARTERS[self.value] * (2 - Fraction(1, 2 ** self.dots))


@dataclass
class State:
    """What is in force on a line of the page as it is read: the clef drawn
    and the key drawn, None where it is not certain."""

    clef: str | None = None
    key: int | None = None
    opens: str | None = None                # the clef the bar just read begins under
    changes: bool = False                   # it changes clef between its notes


@dataclass
class DrawnBar:
    events: list[Event] = field(default_factory=list)      # left to right, small heads among them
    numbers: list[tuple[int, float]] = field(default_factory=list)      # tuplet numbers and their x
    key: int | None = None
    space: float = 0.0
    cue: bool = False                       # another player's notes, small, with the bar's own rest


def _heads(bar: ruled.Bar, line: ruled.Line, marks: Sequence[vector.Glyph], signs: Signs
           ) -> list[Head]:
    out = []
    for mark in marks:
        kind = signs.names.get(mark.key)
        if kind not in _HEADS:
            continue
        steps = (line.y - mark.y) / (line.space / 2)
        place = round(steps)
        if abs(steps - place) > 0.3:
            raise Unsure("a head stands between a line and a space")
        out.append(Head(mark, place, kind, mark.size < _CUE * signs.size,
                        kinds=signs.kinds.get(mark.key, frozenset())))
    if out and all(head.small for head in out):
        # Nothing for them to be grace notes to: a passage set in small heads
        # (a whole publisher's percussion staff is, 2026-12-04) or another player's
        # over this one's rest.  Smaller ones still are their grace notes.
        largest = max(head.mark.size for head in out)
        for head in out:
            head.small = head.mark.size <= 0.9 * largest
    return out


def _stems(bar: ruled.Bar, line: ruled.Line, layer: vector.Layer, heads: Sequence[Head]
           ) -> list[Stem]:
    """The stems of the bar with their heads.  Every black or half head has
    one, and every upright line that is not a barline has a head."""
    space = line.space
    stems: list[Stem] = []
    for s in sorted(ruled._upright(layer), key=lambda s: (s.x0, s.y0)):
        if not bar.x0 + 0.3 * space < s.x0 < bar.x1 - 0.3 * space or s.length < space \
                or s.width > 0.3 * space \
                or s.y1 < line.top - 9 * space or s.y0 > line.bottom + 9 * space:
            continue
        twin = next((t for t in stems if abs(t.x - s.x0) <= 0.1 * space
                     and s.y0 <= t.bottom + 0.05 * space and t.top <= s.y1 + 0.05 * space), None)
        if twin is not None:                # drawn in two pieces, or twice
            twin.top, twin.bottom = min(twin.top, s.y0), max(twin.bottom, s.y1)
            continue
        stems.append(Stem(s.x0, s.y0, s.y1))
    waiting: list[tuple[Head, list[Stem]]] = []
    for head in heads:
        if head.kind == "whole":
            continue
        near = [s for s in stems
                if head.mark.x - 0.25 * space <= s.x <= head.mark.right + 0.25 * space
                and s.top - 0.6 * space <= head.mark.y <= s.bottom + 0.6 * space]
        if not near:
            if head.kind == "either" and "whole" in head.kinds:
                head.kind = "whole"         # a head of two values with no stem is the whole
                continue
            raise Unsure("a head has no stem")
        if len(near) == 1:
            near[0].heads.append(head)
        else:
            waiting.append((head, near))
    ways = {id(s): (min(h.mark.y for h in s.heads) - s.top, s.bottom - max(
        h.mark.y for h in s.heads)) for s in stems if s.heads}
    for head, near in waiting:
        # Notes side by side: the stem at a head's left goes down from it and
        # the one at its right goes up.  (The other way round is the head of
        # a second in a chord, and then no other stem is at it.)
        usual = []
        for s in near:
            above, below = ways.get(id(s), (head.mark.y - s.top, s.bottom - head.mark.y))
            if abs(s.x - head.x) >= 0.3 * space and (
                    below >= 1.2 * space and above <= 0.7 * space if s.x < head.x
                    else above >= 1.2 * space and below <= 0.7 * space):
                usual.append(s)
        if len(usual) != 1:
            raise Unsure("a head stands at two stems")
        usual[0].heads.append(head)
    for stem in stems:
        if not stem.heads:
            if stem.bottom - stem.top >= 1.8 * space and stem.top <= line.bottom + space \
                    and stem.bottom >= line.top - space:
                raise Unsure("a line stands in the bar that is no stem")
            continue
        for head in stem.heads:             # with a stem it is no whole note
            if head.kind == "either":
                left = head.kinds - {"whole"}
                if not left:
                    raise Unsure("a head of a whole note has a stem")
                if len(left) == 1:
                    head.kind = next(iter(left))
        ys = [h.mark.y for h in stem.heads]
        above, below = min(ys) - stem.top, stem.bottom - max(ys)
        if max(above, below) < 1.2 * space or min(above, below) > 0.7 * space:
            raise Unsure("which way a stem goes is not certain")
        stem.up = above > below
        if len({h.small for h in stem.heads}) > 1 or len({h.kind for h in stem.heads}) > 1:
            raise Unsure("heads of two kinds share a stem")
    return [s for s in stems if s.heads]


def _beams(line: ruled.Line, layer: vector.Layer, stems: Sequence[Stem]) -> None:
    """Count the beams at the end of each stem, and the strokes across it."""
    space = line.space
    slabs = [b for b in layer.slabs
             if b.x1 - b.x0 >= 0.5 * space and 0.2 * space <= b.thick <= 0.8 * space
             and min(b.left, b.right) <= line.bottom + 9 * space
             and max(b.left, b.right) >= line.top - 9 * space]
    used: set[int] = set()
    for stem in stems:
        small = all(h.small for h in stem.heads)
        ys = [h.mark.y for h in stem.heads]
        near, far = (min(ys), max(ys)) if stem.up else (max(ys), min(ys))
        here = []
        for k, slab in enumerate(slabs):
            if not slab.x0 - 0.15 * space <= stem.x <= slab.x1 + 0.15 * space:
                continue
            y = slab.at(min(max(stem.x, slab.x0), slab.x1))
            # How far in from the stem's end, towards its heads.
            inward = y - stem.top if stem.up else stem.bottom - y
            length = near - stem.top if stem.up else stem.bottom - near
            if inward < -0.7 * space or inward > length + 0.3 * space:
                continue
            here.append((inward, k, slab, length))
        here.sort(key=lambda one: one[0])
        stack: list[float] = []
        for inward, k, slab, length in here:
            others = [s for s in stems if s is not stem
                      and slab.x0 - 0.15 * space <= s.x <= slab.x1 + 0.15 * space]
            across = slab.x0 < stem.x - 0.25 * space and slab.x1 > stem.x + 0.25 * space \
                and slab.x1 - slab.x0 <= 2.6 * space and not others
            used.add(k)
            if across:
                stem.strokes += 1
                continue
            if stem.strokes:
                raise Unsure("a beam under the strokes of a roll")
            step = inward - stack[-1] if stack else inward
            if stack and step < 0.12 * space:
                continue                    # one beam drawn in two pieces that meet here
            if step > (0.7 if not stack else 1.15) * space or stack and step < 0.4 * space * (
                    0.6 if small else 1.0):
                raise Unsure("a beam that is not at the end of its stem")
            stack.append(inward)
            stem.slabs.append(k)
        stem.beams = len(stack)
    for k, slab in enumerate(slabs):        # a beam no stem of the bar reaches
        if k in used or not stems:
            continue
        if any(slab.x0 <= s.x <= slab.x1 and s.top - space <= slab.at(s.x) <= s.bottom + space
               for s in stems):
            raise Unsure("a beam that is not at the end of its stem")


def _flags(stems: Sequence[Stem], marks: Sequence[vector.Glyph], signs: Signs, space: float
           ) -> dict[int, list[vector.Glyph]]:
    out: dict[int, list[vector.Glyph]] = defaultdict(list)
    for mark in marks:
        if signs.names.get(mark.key) != "flag":
            continue
        near = [s for s in stems if abs(mark.x - s.x) <= 0.4 * space
                and min(abs(mark.y - s.tip), 9e9) <= 2.5 * space
                and s.top - space <= mark.y <= s.bottom + space]
        if len(near) != 1:
            raise Unsure("a flag at no stem")
        out[id(near[0])].append(mark)
    return out


def _dots(marks: Sequence[vector.Glyph], signs: Signs, heads: Sequence[Head],
          rests: Sequence[Event], bar: ruled.Bar, line: ruled.Line,
          layer: vector.Layer) -> None:
    """Give each dot to the head or rest it lengthens; a dot over or under a
    head is a staccato, and the dots of a repeat sign stand at a barline."""
    space = line.space
    thick = [x for x, top, bottom in drawn._thick_uprights(layer, space)
             if top <= line.y <= bottom and min(abs(x - bar.x0), abs(x - bar.x1)) <= 2.5 * space]
    dots = sorted((m for m in marks if signs.names.get(m.key) == "dot"), key=lambda m: m.x)
    for dot in dots:
        x, y = (dot.x + dot.right) / 2, dot.y
        pair = [o for o in dots if o is not dot and abs(o.x - dot.x) <= 0.2 * space
                and abs(abs(o.y - dot.y) - space) <= 0.2 * space]
        if pair and abs((pair[0].y + dot.y) / 2 - line.y) <= 0.2 * space \
                and any(abs(x - other) <= 2.5 * space for other in thick):
            continue
        lengthens = []
        for head in heads:
            away = dot.x - head.mark.right
            if -0.2 * space <= away <= 3.2 * space and abs(y - head.mark.y) <= 0.62 * space:
                lengthens.append((away, abs(y - head.mark.y), head))
        for rest in rests:
            away = x - rest.x
            if 0.4 * space <= away <= 3.2 * space and abs(y - line.y) <= 1.6 * space                     and (rest.y is None or abs(y - rest.y) <= 2.2 * space):
                lengthens.append((away - 0.6 * space, 0.0, rest))
        stacc = [h for h in heads if h.mark.x - 0.3 * space <= x <= h.mark.right + 0.3 * space
                 and abs(y - h.mark.y) >= 0.8 * space]
        if stacc and any(away <= 0.9 * space for away, _level, _what in lengthens):
            stacc = []                      # close behind a head and level with it
        if stacc and lengthens or not stacc and not lengthens:
            raise Unsure("a dot that may belong to more than one sign")
        if stacc:
            continue
        lengthens.sort(key=lambda one: (round(one[0] / space, 1), one[1]))
        # On one stem a dot stands level with its head, or half a space up.
        lengthens[0][2].dots += 1
        others = [o for o in lengthens[1:] if abs(o[0] - lengthens[0][0]) <= 0.4 * space
                  and not (isinstance(o[2], Head) and isinstance(lengthens[0][2], Head))]
        if others or isinstance(lengthens[0][2], Event) and any(
                isinstance(o[2], Head) and o[0] <= 1.5 * space for o in lengthens):
            raise Unsure("a dot that may belong to more than one sign")


def _even(dots: set[int], heads: Sequence[Head]) -> set[int]:
    """The dots of one chord are as many behind every head.  Where two heads
    are next to each other the dots are moved apart, and both were nearer the
    one (all five dotted seconds of a real part)."""
    total = sum(h.dots for h in heads)
    if len(dots) > 1 and total % len(heads) == 0:
        return {total // len(heads)}
    return dots


def _signature(row: Sequence[vector.Glyph], clefs: Sequence[str], signs: Signs,
               line: ruled.Line) -> int:
    """The sharps (or minus the flats) that these characters, left to right,
    are the key signature of, under one of `clefs`: naturals that take an old
    one back, then sharps or flats on the lines a signature has them on.
    Raises where they are no signature."""
    kinds = [signs.names[m.key] for m in row]
    while kinds and kinds[0] == "accid_natural":
        kinds, row = kinds[1:], row[1:]
    if not row:
        return 0
    if len(row) > 7 or len(set(kinds)) != 1 or kinds[0] not in ("accid_sharp", "accid_flat"):
        raise Unsure("the key signature could not be read")
    sharp = kinds[0] == "accid_sharp"
    steps = [(line.y - m.y) / (line.space / 2) for m in row]
    for clef in clefs:
        if all(abs(step - round(step)) <= 0.3
               and _LETTERS[(_MIDDLE[clef] + round(step)) % 7] == letter
               for step, letter in zip(steps, _SHARPS if sharp else _FLATS)):
            return len(row) if sharp else -len(row)
    raise Unsure("the key signature could not be read")


def _at_head(accidentals: Sequence[vector.Glyph], after: float, first: float, space: float,
             heads: Sequence[Head]) -> list[vector.Glyph]:
    """The accidentals that follow a clef closely and are no note's own."""
    taken, at = [], after
    for mark in sorted((m for m in accidentals if after < m.x < first), key=lambda m: m.x):
        if mark.x - at > (1.0 if taken else 3.5) * space \
                or any(-0.4 * space <= h.mark.x - mark.right <= 0.8 * space
                       and abs(h.mark.y - mark.y) <= 0.3 * space for h in heads):
            break
        taken.append(mark)
        at = mark.right
    return taken


def _alters(heads: list[Head], accidentals: list[vector.Glyph], signs: Signs, key: int | None,
            space: float) -> None:
    """Give each accidental to its note, and each head what it sounds."""
    for mark in sorted(accidentals, key=lambda m: m.x):
        near = [(h.mark.x - mark.right, k) for k, h in enumerate(heads)
                if -0.3 * space <= h.mark.x - mark.right <= 4.5 * space
                and abs(h.mark.y - mark.y) <= 0.3 * space]
        if not near:
            raise Unsure("an accidental with no note")
        head = heads[min(near)[1]]
        if head.accidental is not None:
            raise Unsure("a note with two accidentals")
        head.accidental = _ALTER[signs.names[mark.key].split("_", 1)[1]]
    held: dict[tuple[str, int], int] = {}
    for head in sorted(heads, key=lambda h: h.x):
        if head.clef == "percussion":
            # Another player's notes, small, may be a pitched instrument's on
            # the percussion staff: the owner's second part draws a
            # glockenspiel's E flat there (bar 349).  The sign is kept and
            # drawn; what sounds is the staff's place.
            # So may full-size ones be: whether the reading has the sign is
            # asked in `_one` (39 bars of bells in two publishers' parts).
            head.alter = 0
            continue
        if head.accidental is not None:
            held[(head.clef, head.place)] = head.accidental
        if (head.clef, head.place) in held:
            head.alter = held[(head.clef, head.place)]
            continue
        if key is None:
            raise Unsure("the key signature is not certain")
        letter = _LETTERS[(_MIDDLE[head.clef] + head.place) % 7]
        head.alter = 1 if letter in _SHARPS[:max(key, 0)] else \
            -1 if letter in _FLATS[:max(-key, 0)] else 0


def _octave_figure(clef: vector.Glyph, line: ruled.Line, layer: vector.Layer) -> bool:
    """An 8 or a 15 stands over or under a clef.  The number of the line's
    first bar, which may stand there too, is not one, and neither is a
    rehearsal mark's over the bar a clef in the middle of a line leads to."""
    space = line.space
    words: list[list[vector.Glyph]] = []
    for g in sorted((g for g in layer.glyphs if g.text in "0123456789"
                     and line.top - 3.5 * space <= g.y <= line.bottom + 3.5 * space
                     and not line.top <= g.y <= line.bottom
                     and clef.x - 8 * space <= g.x <= clef.right + 2 * space),
                    key=lambda g: (round(g.y, 1), g.x)):
        if words and abs(words[-1][-1].y - g.y) < 0.2 and g.x - words[-1][-1].right <= 0.3 * space:
            words[-1].append(g)
        else:
            words.append([g])
    return any("".join(g.text for g in word) in _OCTAVES and "".join(g.text for g in word) != str(line.number)
               and word[-1].right >= clef.x - 0.3 * space and word[0].x <= clef.right
               for word in words)


def _with_figure(mark: vector.Glyph, name: str, clefs: Sequence[vector.Glyph], signs: Signs) -> str | None:
    """What a character named as a clef with an 8 or a 15 is, here.  In a font
    where clef and figure are two characters both are called so: each has to
    have the other beside it, and nothing else, or the clef stands on this
    line without its figure (or the figure is another's)."""
    beside = [m for m in clefs if m is not mark and abs(m.x - mark.x) <= 3 * mark.size]
    alike = [m for m in beside if signs.names[m.key] == signs.names[mark.key] and m.key != mark.key]
    two = any(key != mark.key and called == signs.names[mark.key] for key, called in signs.names.items())
    return _OCTAVE_CLEFS[name] if len(alike) == len(beside) == int(two) else None


def _metronome(head: Head, layer: vector.Layer, space: float) -> bool:
    """The note of a tempo mark: an equals sign stands right of it."""
    return any(g.text == "=" and 0 < g.x - head.mark.x <= 6 * space
               and abs(g.y - head.mark.y) <= 2 * space for g in layer.glyphs)


def _is_cue(page: DrawnBar, signs: Signs) -> bool:
    """Another player's notes: small ones, over the whole rest of this one."""
    heads = [h for e in page.events for h in e.heads]
    return bool(heads) and any(map(_silent, page.events)) and all(
        h.mark.size < _CUE * signs.size for h in heads)


def _in_word(mark: vector.Glyph, layer: vector.Layer) -> bool:
    """A character with a letter of its own font close beside it: "Tamb.", "(A2)"."""
    return mark.code < 128 and (chr(mark.code).isalnum() or chr(mark.code) in ".,()-'") and any(
        o.font == mark.font and o is not mark and o.code < 128 and chr(o.code).isalpha()
        and abs(o.y - mark.y) < 0.05 * mark.size
        and -0.2 * mark.size <= max(o.x - mark.right, mark.x - o.right) <= 0.2 * mark.size
        for o in layer.marks)


def _in_text(mark: vector.Glyph, layer: vector.Layer, signs: Signs) -> bool:
    """A character of a run of text in fonts that draw no heads, the run
    holding a letter or an equals sign: a tempo mark "q = 108" just over the
    staff, its note in one font and its number in another, stopped three bars
    of a timpani part and two of a percussion part (2026-12-09).  A number
    alone is not text: it may count a tuplet."""
    if mark.code >= 128 or not chr(mark.code).strip():
        return False
    level = [o for o in layer.marks if o.font not in signs.fonts and o.code < 128
             and chr(o.code).strip() and abs(o.y - mark.y) < 0.1 * max(o.size, mark.size)]
    run, grew = [mark], True
    while grew:
        grew = False
        for o in level:
            if any(o is r for r in run):
                continue
            if any(-0.1 * r.size <= o.x - r.right <= 0.5 * r.size
                   or -0.1 * r.size <= r.x - o.right <= 0.5 * r.size for r in run):
                run.append(o)
                grew = True
    return len(run) > 1 and any(chr(r.code).isalpha() or chr(r.code) == "=" for r in run)


def _head_digit(mark: vector.Glyph, line: ruled.Line, signs: Signs) -> bool:
    """A digit of the bar number printed over the head of the line, in a
    font that draws no heads."""
    space = line.space
    return line.number is not None and mark.font not in signs.fonts and mark.code < 128 \
        and chr(mark.code) in str(line.number) and mark.y < line.top \
        and mark.x <= line.x0 + 6 * space


def _may_sound(mark: vector.Glyph, line: ruled.Line, layer: vector.Layer, signs: Signs) -> bool:
    """A character nobody has named may be a head or lie on one: it stands on
    the staff, at a stem, or on a ledger line.  (A word's letters and the
    small circle a hairpin starts from do none of these.)"""
    space = line.space
    if mark.font not in signs.fonts and (_in_word(mark, layer) or _in_text(mark, layer, signs)):
        return False        # a letter of a word, which may stand low over the staff
    if line.top - 0.6 * space <= mark.y <= line.bottom + 0.6 * space:
        return True
    if mark.font not in signs.fonts and mark.code < 128 and chr(mark.code).isalnum():
        return False        # a letter of a word; the side of a rehearsal box was its stem
    left, right = mark.x - 0.2 * space, mark.right + 0.2 * space
    if any(left <= s.x0 <= right and s.length >= 1.5 * space and s.width <= 0.3 * space
           and s.y0 - 0.3 * space <= mark.y <= s.y1 + 0.3 * space
           and s.y0 <= line.bottom + 4 * space and s.y1 >= line.top - 4 * space
           for s in ruled._upright(layer)):
        return True
    return any(abs(s.y1 - s.y0) < 0.05 * space and space <= s.length <= 3.5 * space
               and s.x0 <= (mark.x + mark.right) / 2 <= s.x1 and abs(s.y0 - mark.y) <= 0.6 * space
               for s in layer.strokes)


def _may_be_clef(mark: vector.Glyph, marks: Sequence[vector.Glyph], signs: Signs,
                 line: ruled.Line) -> bool:
    """Whether a character nobody named may be a clef or a key signature,
    which would change every bar after it on the line.  Not where it stands
    off the staff (a clef's pen is on it, a signature's at most a step over or
    under it); not where the detector, boxing it, mostly called it another
    sort of sign; not where copies of it stand one over another (the three
    strokes of a roll, an upright wavy line).  Before this, one such
    character made the clef unknown for the rest of its line: 265 bars of the
    finding side said "the clef is not certain", most of them after a roll's
    strokes, a multi-bar rest's sign or a slash head (2026-12-09)."""
    space = line.space
    if abs(line.y - mark.y) > 5.5 * space / 2:
        return False
    boxed = signs.boxed.get(mark.key, Counter())
    clefs = sum(n for sort, n in boxed.items() if sort.startswith(("clef_", "accid_")))
    if sum(boxed.values()) and clefs < SEEN * sum(boxed.values()):
        return False
    return not any(o is not mark and o.key == mark.key and abs(o.x - mark.x) <= 0.5 * space
                   and abs(o.y - mark.y) >= 0.5 * space for o in marks)


def read_bar(bar: ruled.Bar, line: ruled.Line, layer: vector.Layer,
             marks: Sequence[vector.Glyph], signs: Signs, state: State, opens: bool
             ) -> DrawnBar:
    """One printed bar from its drawing.  `marks` are the characters over,
    on and under it; `state` is what the line has in force and is moved on;
    `opens` says it is the first of its line.  Raises `Unsure`."""
    space = line.space
    named = [(m, signs.names.get(m.key)) for m in marks]
    # The clef and the key first: what is wrong there is wrong for the bars after.
    clefs = sorted((m for m, name in named if name and name.startswith("clef_")),
                   key=lambda m: m.x)
    accidentals = [m for m, name in named if name and name.startswith("accid_")]
    if opens:
        state.clef = state.key = None
    changes = [(bar.x0 - space, state.clef)]
    for mark in clefs:
        name = signs.names[mark.key].split("_", 1)[1]
        name = "percussion" if name == "perc" else name
        if name in _OCTAVE_CLEFS:
            changes.append((mark.x, _with_figure(mark, name, clefs, signs)))
            continue
        changes.append((mark.x, name if name in _MIDDLE
                        and not _octave_figure(mark, line, layer) else None))
    changes.sort(key=lambda one: one[0])
    if clefs:
        state.clef = changes[-1][1]
    sounds = [m.x for m, name in named if name and (name in _HEADS and m.font in signs.fonts
                                                    or name.startswith("rest_"))] or [(bar.x0 + bar.x1) / 2]
    state.opens = [name for x, name in changes if x < min(sounds)][-1]
    state.changes = any(min(sounds) <= x <= max(sounds) for x, _name in changes)
    nameless = [m for m, name in named if name is None and m.key not in signs.digits
                and m.size >= 0.75 * signs.size     # not words
                and line.top - 1.2 * space <= m.y <= line.bottom + 1.2 * space]
    held_key, state.key = state.key, None if accidentals else state.key    # until it is read
    heads = [h for h in _heads(bar, line, [
        m for m, name in named if name in _HEADS and m.font in signs.fonts],
        signs) if not _metronome(h, layer, space)]
    first = min([h.mark.x for h in heads]
                + [m.x for m, name in named if name and name.startswith("rest_")], default=bar.x1)
    last = max([h.mark.x for h in heads]
               + [m.x for m, name in named if name and name.startswith("rest_")], default=bar.x0)
    outside = [m for m in nameless if m.x > last or m.x < first and not any(
        -0.4 * space <= h.mark.x - m.right <= 0.8 * space
        and abs(h.mark.y - m.y) <= 0.3 * space for h in heads)]
    if outside:
        # A clef or a signature the detector never named: not only this bar is
        # unsure but every one after it on the line.  (A lone natural took the
        # key back in one bar, and the next was held against the old key.)
        # Anything else stops only its own bar.
        if any(_may_be_clef(m, marks, signs, line) for m in outside):
            state.clef = state.key = None
        raise Unsure("a character that has no name")
    for head in heads:
        clef = [name for x, name in changes if x < head.mark.x][-1]
        if clef is None:
            raise Unsure("the clef is not certain")
        head.clef = clef
    key_marks: list = []
    if opens:
        if not clefs or None in (changes[1][1], changes[-1][1]):     # the line's own, and the last
            raise Unsure("the clef is not certain")
        key_marks = _at_head(accidentals, clefs[0].right, first, space, heads)
        held_key = _signature(key_marks, ["G2"] if changes[1][1] == "percussion"
                              else [changes[1][1]], signs, line)
    own = [m for m in accidentals if not any(m is k for k in key_marks)]
    lone = sorted((m for m in own if not any(
        -0.3 * space <= h.mark.x - m.right <= 4.5 * space
        and abs(h.mark.y - m.y) <= 0.3 * space for h in heads)), key=lambda m: m.x)
    if lone:                                # a change of key in the middle of a line
        if opens or lone[-1].right > first or lone[0].x - bar.x0 > 4 * space \
                or any(b.x - a.right > space for a, b in zip(lone, lone[1:])) \
                or any(m.x < lone[-1].x for m in own if not any(m is k for k in lone)):
            raise Unsure("a change of key is drawn here")
        # A clef on its way to the bar after is drawn behind the signature.
        under = {name for _x, name in changes if name} - {"percussion"} or {"G2"}
        held_key = _signature(lone, sorted(under), signs, line)
        own = [m for m in own if not any(m is k for k in lone)]
    key = state.key = held_key
    if any(name == "again" for _m, name in named):
        raise Unsure(AMONG if heads or any(name.startswith("rest_") for _m, name in named if name) else AGAIN)
    for mark, name in named:                # nothing may be left over
        if name == "changes":
            raise Unsure("a sign that changes what is played")
        if name is None and mark.key not in signs.digits and _may_sound(mark, line, layer, signs) \
                and not (opens and _head_digit(mark, line, signs)):
            raise Unsure("a character that has no name")
    stems = _stems(bar, line, layer, heads)
    _beams(line, layer, stems)
    over_wholes = []
    for mark in (m for m, name in named if name == "stroke"):
        middle = (mark.x + mark.right) / 2
        on = [s for s in stems if min(abs(s.x - middle), abs(s.x - mark.x)) <= 0.25 * space
              and s.top - 0.3 * space <= mark.y <= s.bottom + 0.3 * space]
        if len(on) == 1:
            on[0].strokes += signs.strokes.get(mark.key, 1)
        elif not on and any(h.kind == "whole" and h.mark.x <= middle <= h.mark.right
                            for h in heads):
            over_wholes += [middle] * signs.strokes.get(mark.key, 1)
        else:
            raise Unsure("a stroke of a roll at no stem")
    for slab in layer.slabs:                # or as shapes: short, over or under a whole note
        if not 0.7 * space <= slab.x1 - slab.x0 <= 2.6 * space \
                or not 0.2 * space <= slab.thick <= 0.8 * space:
            continue
        if any(h.kind == "whole" and abs(h.x - slab.x) <= 0.6 * space
               and abs(h.mark.y - slab.y) <= 4.5 * space for h in heads) and not any(
                slab.x0 - 0.15 * space <= s.x0 <= slab.x1 + 0.15 * space and s.length >= space
                and s.y0 - space <= slab.y <= s.y1 + space for s in ruled._upright(layer)):
            over_wholes.append(slab.x)
    flags = _flags(stems, marks, signs, space)
    out = DrawnBar(key=key, space=space)
    rests = []
    for mark, name in named:
        if not name or not name.startswith("rest_"):
            continue
        value = name.split("_", 1)[1]
        if value not in frame._QUARTERS:
            raise Unsure("a rest of unknown length")
        rests.append(Event((mark.x + mark.right) / 2, True, value,
                           at=(mark.x + mark.right) / 2, y=mark.y))
    _dots(marks, signs, heads, rests, bar, line, layer)
    _alters(heads, own, signs, key, space)
    for stem in stems:
        kind = stem.heads[0].kind
        halved = stem.beams
        for mark in () if stem.heads[0].small else flags.get(id(stem), ()):
            if mark.key not in signs.flags:
                raise Unsure("a flag that has no name")
            halved += signs.flags[mark.key]
        choices: tuple[str, ...] = ()
        if kind == "either":                # half or black: a beam or a flag says black
            if halved:
                for head in stem.heads:
                    head.kind = "black"
                kind = "black"
            else:
                choices = ("half", "quarter")
        if kind == "half":
            if halved:
                raise Unsure("a hollow head with a beam")
            value = "half"
        elif halved < len(_VALUES):
            value = _VALUES[halved]
        else:
            raise Unsure("more beams than a note has")
        dots = _even({h.dots for h in stem.heads}, stem.heads)
        if len(dots) != 1:
            raise Unsure("a dot that may belong to more than one sign")
        xs = sorted(h.x for h in stem.heads)
        out.events.append(Event(xs[len(xs) // 2], False, value, dots.pop(), list(stem.heads),
                                stem.strokes, stem.heads[0].small, stem.x, stem=stem,
                                choices=choices))
    wholes = sorted((h for h in heads if h.kind == "whole"), key=lambda h: h.x)
    groups: list[list[Head]] = []
    for head in wholes:
        if groups and head.x - groups[-1][0].x <= 1.6 * space:
            groups[-1].append(head)
        else:
            groups.append([head])
    for group in groups:
        dots = _even({h.dots for h in group}, group)
        if len(dots) != 1:
            raise Unsure("a dot that may belong to more than one sign")
        out.events.append(Event(group[0].x, False, "whole", dots.pop(), group,
                                sum(1 for x in over_wholes if abs(x - group[0].x) <= space),
                                group[0].small, group[0].x))
    out.events += rests
    out.events.sort(key=lambda e: e.x)
    number_row: list[list] = []
    for mark in sorted((m for m, name in named if name == "number" or m.key in signs.digits),
                       key=lambda m: m.x):
        if any(mark is m for m in bar.over) or mark.font not in signs.fonts and _in_word(mark, layer):
            continue
        if signs.number_size and mark.size > 1.2 * signs.number_size and mark.font not in signs.fonts:
            continue                        # the number of a bar, in the same family of letters
        if mark.key not in signs.digits:
            raise Unsure("a number that could not be read")
        if number_row and abs(number_row[-1][3] - mark.y) < 0.1 * space \
                and mark.x - number_row[-1][2] <= 0.4 * space:
            number_row[-1][0] = number_row[-1][0] * 10 + signs.digits[mark.key]
            number_row[-1][2] = mark.right
        else:
            number_row.append([signs.digits[mark.key], mark.x, mark.right, mark.y])
    out.numbers = [(n, (a + b) / 2) for n, a, b, _y in number_row]
    return out


def _silent(event: Event) -> bool:
    return event.rest and event.value == "whole" and not event.dots


def lay(events: Sequence[Event], numbers: Sequence[tuple[int, float]], length: Fraction,
        space: float) -> list[tuple[Event, Fraction, Fraction, int | None]] | None:
    """The events of one voice as (event, onset, length, which tuplet), where
    they fill a bar of `length` in order; None where they do not, or do in
    more ways than one.  Each number drawn stands over the middle of the notes
    it counts and they come to that many of one value (`_tuplets`)."""
    row = sorted((e for e in events if not e.small), key=lambda e: e.x)
    if not row or any(b.x - a.x < 0.9 * space for a, b in zip(row, row[1:])):
        return None
    # The usual span under each number first; the others (`stems.OTHER`: five
    # quarters in 3/4, seven eighths in 3/4) only where that fills nothing.
    for loose in (False, True):
        out = _lay(row, numbers, length, space, loose)
        if out != []:
            return out
    return None


#: The most heads of two values one bar is tried with (two ways each).
_CHOICES = 8
TWO_VALUES = "a head drawn alike for two values"


def _fills(events: Sequence[Event], numbers: Sequence[tuple[int, float]], length: Fraction,
           space: float) -> int:
    """How many ways (0, 1, or 2 for more) the events of one voice fill a bar
    of `length`, as `lay` lays them."""
    row = sorted((e for e in events if not e.small), key=lambda e: e.x)
    if not row or any(b.x - a.x < 0.9 * space for a, b in zip(row, row[1:])):
        return 0
    for loose in (False, True):
        out = _lay(row, numbers, length, space, loose)
        if out != []:
            return 1 if out else 2
    return 0


def one_value(page: DrawnBar, metre: tuple[int, int] | None) -> None:
    """Give each head of two values (`Event.choices`: half or quarter, where
    no beam or flag says) the value with which the bar fills its metre, where
    exactly one way of choosing does; raises `Unsure` otherwise.  A notation
    program draws one cross head for a half note and a quarter, so its value
    is not in the character; on a timpani part the detector called it half 38
    times, quarter 17 and eighth 16 (2026-12-09)."""
    import itertools

    open_ = [e for e in page.events if e.choices]
    if not open_:
        return
    if metre is None or len(open_) > _CHOICES:
        raise Unsure(TWO_VALUES)
    length = Fraction(metre[0] * 4, metre[1])
    voice = [e for e in page.events if not _silent(e)]
    found: list[tuple[str, ...]] = []
    for values in itertools.product(*(e.choices for e in open_)):
        for event, value in zip(open_, values):
            event.value = value
        ways = _fills(voice, page.numbers, length, page.space)
        found += [values] * ways
        if len(found) > 1:
            break
    if len(found) != 1:
        raise Unsure(TWO_VALUES)
    for event, value in zip(open_, found[0]):
        event.value, event.choices = value, ()
        for head in event.heads:
            head.kind = "half" if value == "half" else "black"


def _in_time(page: DrawnBar, metre: tuple[int, int] | None) -> None:
    """Small heads the bar cannot do without are played in time and not
    graces: a soft stroke before an accent in one beam with it, or what the
    player may leave out.  Only where the full-size notes and rests do not
    fill the metre and all of them together do, in one way: six bars of four
    of the owner's parts, none of 41 with real graces (2027-01-01).  They
    counted as notes the reading had too many of."""
    if metre is None or not any(e.small for e in page.events):
        return
    length = Fraction(metre[0] * 4, metre[1])
    voice = [e for e in page.events if not _silent(e)]
    if _fills(voice, page.numbers, length, page.space) \
            or _fills([replace(e, small=False) for e in voice], page.numbers, length, page.space) != 1:
        return
    for event in page.events:
        event.small = False


def _ratios(number: int, loose: bool) -> list[Fraction]:
    """What a tuplet of this number may make of its notes' length: the usual,
    and with `loose` the other spans it is printed over (`stems.OTHER`)."""
    out = [_PLAYED[number]] if number in _PLAYED else []
    return out + [Fraction(m, number) for m in stems.OTHER.get(number, ()) if loose]


def _beamed(a: Event, b: Event) -> bool:
    return a.stem is not None and b.stem is not None and bool(set(a.stem.slabs) & set(b.stem.slabs))


def _lay(row: Sequence[Event], numbers: Sequence[tuple[int, float]], length: Fraction,
         space: float, loose: bool) -> list | None:
    """`lay` with these ratios: [] where nothing fills the bar."""
    choices = []
    for number, middle in numbers:
        mine = []
        for a in range(len(row)):
            total = Fraction(0)
            for b in range(a, len(row)):
                total += row[b].length
                if b == a or not _ratios(number, loose) or not _power_of_two(total / number) \
                        or total / number < min(e.length for e in row[a:b + 1]):
                    continue
                off = min(abs((row[a].x + row[b].x) / 2 - middle), abs((row[a].at + row[b].at) / 2 - middle))
                # Given another span, a group is all that its beam ties.
                if loose and ((a > 0 and _beamed(row[a - 1], row[a]))
                              or (b + 1 < len(row) and _beamed(row[b], row[b + 1]))):
                    continue
                if off <= 0.8 * space:
                    mine.extend((a, b, total * ratio, total) for ratio in _ratios(number, loose))
        if not mine:
            return []
        choices.append(mine)
    plain, found = sum((e.length for e in row), Fraction(0)), []

    def pick(k: int, taken: list) -> None:
        if len(found) > 1:
            return
        if k == len(choices):
            if plain - sum(t[3] - t[2] for t in taken) == length:
                found.append(list(taken))
            return
        for one in choices[k]:
            if all(one[1] < t[0] or one[0] > t[1] for t in taken):
                pick(k + 1, [*taken, one])

    pick(0, [])
    if not found:
        return []
    if len(found) != 1:
        return None
    groups = sorted(found[0])
    out, at = [], Fraction(0)
    for k, event in enumerate(row):
        group = next((g for g, one in enumerate(groups) if one[0] <= k <= one[1]), None)
        long = event.length * (groups[group][2] / groups[group][3] if group is not None else 1)
        out.append((event, at, long, group))
        at += long
    return out


def learn_flags(pages: Sequence, signs: Signs, boxes) -> None:
    """How many beams a flag stands for, by the value the detector gave the
    heads of the stems that have that one flag and no beam."""
    votes: dict[Key, Counter] = defaultdict(Counter)
    for line, layer, marks_of in pages:
        arrays = _arrays(boxes.get(line.page) or ())
        if arrays is None:
            continue
        for bar, marks in marks_of:
            if not any(signs.names.get(m.key) == "flag" for m in marks):
                continue
            try:
                heads = _heads(bar, line, [m for m in marks if m.font in signs.fonts], signs)
                stems = _stems(bar, line, layer, heads)
                _beams(line, layer, stems)
                flags = _flags(stems, marks, signs, line.space)
            except Unsure:
                continue
            for stem in stems:
                mine = flags.get(id(stem), [])
                if len(mine) != 1 or stem.beams:
                    continue
                for head in stem.heads:
                    name = (_over(head.mark, arrays) or "").split("_", 1)[-1]
                    if name in _VALUES:
                        votes[mine[0].key][_VALUES.index(name)] += 1
    for key, counted in votes.items():
        count, n = counted.most_common(1)[0]
        if count and n >= LEAST and n >= PURE * sum(counted.values()):
            signs.flags[key] = count


def _rare_flags(pages: Sequence, signs: Signs) -> None:
    """A flag the piece has once or twice, which the detector never named: the
    character at the tip of a stem that has no beam.  What it is worth is what
    the bars it is in fill their metre with, where only one value does."""
    where: dict[Key, list] = defaultdict(list)
    metre: tuple[int, int] | None = None
    for line, layer, bars in pages:
        for k, (bar, marks) in enumerate(bars):
            metre = None if bar.unread else bar.metre or metre
            for mark in marks:
                if signs.names.get(mark.key) is None and mark.font in signs.fonts                         and mark.key not in signs.digits:
                    where[mark.key].append((line, layer, bars, k, mark, metre))
    for key, found in where.items():
        found = [one for one in found if one[-1] is not None]
        if not 0 < len(found) <= 6:
            continue
        tips = True
        for line, layer, bars, k, mark, _metre in found:
            bar, marks = bars[k]
            try:
                heads = _heads(bar, line, [m for m in marks if m.font in signs.fonts], signs)
                stems = _stems(bar, line, layer, heads)
                _beams(line, layer, stems)
            except Unsure:
                tips = False
                break
            tips = tips and any(abs(mark.x - s.x) <= 0.4 * line.space and abs(mark.y - s.tip) <= 2.5 * line.space
                                and not s.beams and s.heads[0].kind == "black" for s in stems)
        if not tips:
            continue
        fits = {}
        for value in (1, 2, 3):
            signs.names[key], signs.flags[key] = "flag", value
            fits[value] = sum(_fills_with(line, layer, bars, k, signs, metre)
                              for line, layer, bars, k, _mark, metre in found)
        best = max(fits.values())
        if best and sum(n > 0 for n in fits.values()) == 1:
            signs.flags[key] = max(fits, key=fits.get)
        else:
            del signs.names[key], signs.flags[key]


def _fills_with(line, layer, bars, k: int, signs: Signs, metre: tuple[int, int]) -> bool:
    state, page = State(), None
    for n, (bar, marks) in enumerate(bars[:k + 1]):
        try:
            page = read_bar(bar, line, layer, marks, signs, state, n == 0)
            if n == k:
                one_value(page, metre)
        except Unsure:
            page = None
    return page is not None and lay([e for e in page.events if not _silent(e)], page.numbers,
                                    Fraction(metre[0] * 4, metre[1]), page.space) is not None


# ----------------------------------------------------------- the file's bar

@dataclass
class Note:
    """A chord or a rest of the file."""

    onset: Fraction
    length: Fraction
    rest: bool
    value: str
    dots: int
    ratio: Fraction                         # played over printed: 2/3 in a triplet
    actual: int                             # the number a tuplet prints, 1 outside one
    heads: list[tuple[int | None, int, str]]        # (place, alter, clef)
    stream: int
    whole_bar: bool = False
    small: bool = False
    roll: int = 0
    held: bool = False                      # tied to the note before
    nodes: list = field(default_factory=list, compare=False, repr=False)    # its <note>s, head by head


@dataclass
class FileBar:
    notes: list[Note] = field(default_factory=list)
    length: Fraction = Fraction(0)          # of the metre in force
    metre: tuple[int, int] | None = None
    keys: set[int] = field(default_factory=set)
    rests: int = 1                          # the N of a multi-bar rest that starts here
    streams: list[tuple[Fraction, Fraction]] = field(default_factory=list)
    unsure: str = ""


def file_bars(part: ET.Element, staff: int = 1) -> list[FileBar]:
    """Every measure of one staff of the file, with what is in force in it."""
    divisions, clef, key, metre, lines = 1, None, 0, None, 5
    tied: dict[int | None, int] = {}        # place of a note a tie starts at -> what it sounds
    out = []
    for measure in part.findall("measure"):
        bar = FileBar()
        cursor = Fraction(0)
        stream, start, unsure = 0, Fraction(0), ""
        last: Note | None = None
        for child in measure:
            if child.tag == "attributes":
                text = (child.findtext("divisions") or "").strip()
                divisions = int(text) if text.isdigit() and int(text) else divisions
                for node in child.findall("key"):
                    if node.get("number") in (None, str(staff)):
                        text = (node.findtext("fifths") or "").strip()
                        key = int(text) if text.lstrip("-").isdigit() else key
                for node in child.findall("clef"):
                    if (node.get("number") or "1") != str(staff):
                        continue
                    sign = (node.findtext("sign") or "").strip()
                    shift = (node.findtext("clef-octave-change") or "0").strip()
                    clef = sign if sign == "percussion" else \
                        sign + (node.findtext("line") or "").strip()
                    if shift not in ("0", ""):
                        clef += shift if shift.startswith("-") else f"+{shift}"
                node = child.find("time")
                if node is not None:
                    _n, metre = frame._stated(measure)
                for node in child.findall("staff-details"):
                    text = (node.findtext("staff-lines") or "").strip()
                    if node.get("number") in (None, str(staff)) and text.isdigit():
                        lines = int(text)
                text = (child.findtext("measure-style/multiple-rest") or "").strip()
                if text.isdigit():
                    bar.rests = max(int(text), 1)
                continue
            if child.tag == "backup":
                bar.streams.append((start, cursor))
                cursor = max(cursor - Fraction(frame._ticks(child), divisions), Fraction(0))
                stream, start = stream + 1, cursor
                continue
            if child.tag == "forward":
                bar.streams.append((start, cursor))
                cursor += Fraction(frame._ticks(child), divisions)
                stream, start = stream + 1, cursor
                continue
            if child.tag != "note":
                continue
            length = Fraction(frame._ticks(child), divisions)
            if (child.findtext("staff") or "1").strip() != str(staff):
                cursor += length if frame._counts(child) else 0
                continue
            small = child.find("grace") is not None
            rest = child.find("rest")
            roll = sum(int(t.text or 3) for t in child.findall("notations/ornaments/tremolo")
                       if t.get("type", "single") == "single" and (t.text or "3").strip().isdigit())
            height = rhythm._height(child)
            place = None
            if rest is None:
                middle = _ONE_LINE if lines == 1 else _MIDDLE.get(clef or "")
                if height is None or middle is None:
                    unsure = unsure or "the reading's clef is not one that is read here"
                else:
                    place = height - middle
            text = (child.findtext("pitch/alter") or "0").strip()
            alter = int(text) if text.lstrip("-").isdigit() else 99
            head = (place, alter, clef or "")
            ties = {t.get("type") for t in child.findall("tie")}
            if "stop" in ties and tied.get(place, alter) != alter:
                unsure = unsure or "a tied note changes what it sounds"
            if "start" in ties:
                tied[place] = alter
            else:
                tied.pop(place, None)
            value = (child.findtext("type") or "").strip()
            dots = len(child.findall("dot"))
            if child.find("chord") is not None and last is not None and rest is None:
                last.heads.append(head)
                last.nodes.append(child)
                last.held = last.held or "stop" in ties
                if (value, dots) != (last.value, last.dots) or not small and \
                        length != last.length:
                    unsure = unsure or "the reading has a chord of two values"
                continue
            actual = int(child.findtext("time-modification/actual-notes") or 1)
            normal = int(child.findtext("time-modification/normal-notes") or 1)
            ratio = Fraction(normal, actual)
            last = Note(cursor, length, rest is not None, value, dots, ratio, actual,
                        [] if rest is not None else [head], stream,
                        rest is not None and rest.get("measure") == "yes", small, roll,
                        "stop" in ties, [child])
            bar.notes.append(last)
            bar.keys.add(key)
            if small:
                last.length = Fraction(0)
                continue
            cursor += length
        bar.streams.append((start, cursor))
        bar.metre = metre
        if metre:
            bar.length = Fraction(metre[0] * 4, metre[1])
        bar.keys.add(key)
        bar.unsure = unsure
        out.append(bar)
    return out


# --------------------------------------------------------------- the two held

def _say(event: Event) -> str:
    what = ("dotted " if event.dots == 1 else "double-dotted " if event.dots == 2 else "") \
        + event.value
    return f"a {what} rest" if event.rest else f"a {what}"


def _named(note: Note) -> str:
    what = ("dotted " if note.dots == 1 else "double-dotted " if note.dots == 2 else "") \
        + (note.value or "note of no value")
    return f"a {what} rest" if note.rest else f"a {what}"


def _beat(onset: Fraction) -> str:
    return f"beat {float(onset) + 1:g}"


_ACCIDENTAL = {0: "natural", 1: "sharp", -1: "flat", 2: "double sharp", -2: "double flat"}


def _one(event: Event, note: Note) -> list[str]:
    """What is different between a thing drawn and a thing in the file."""
    where = _beat(note.onset)
    if event.rest != note.rest:
        return [f"at {where} the original draws {_say(event)} and the reading has {_named(note)}"]
    out = []
    if note.rest and note.whole_bar:
        if event.value != "whole" or event.dots:
            out.append(f"at {where} the original draws {_say(event)} and the reading a bar's rest")
        return out
    if (event.value, event.dots) != (note.value, note.dots) and not note.small:
        out.append(f"at {where} the original draws {_say(event)} and the reading has {_named(note)}")
    if note.rest:
        return out
    drawn = sorted((h.place, h.alter, h.clef) for h in event.heads)
    held = sorted(note.heads, key=lambda h: (h[0] if h[0] is not None else 99, h[1]))
    if len(drawn) != len(held):
        out.append(f"at {where} the original draws {len(drawn)} head(s) on one stem and the reading "
                   f"has {len(held)}")
    elif [h[0] for h in drawn] != [h[0] for h in held]:
        steps = [a[0] - b[0] for a, b in zip(drawn, held) if a[0] != b[0]]
        how = "; ".join(f"{abs(s)} step(s) {'higher' if s > 0 else 'lower'}" for s in steps)
        out.append(f"at {where} a head is drawn {how} than the reading's note")
    elif [h[2] for h in drawn] != [h[2] for h in held]:
        out.append(f"at {where} the original has a {drawn[0][2]} clef in force and the reading "
                   f"{held[0][2]}")
    elif [h[1] for h in drawn] != [h[1] for h in held]:
        if note.held:                       # an accidental goes on over a barline with its tie
            raise Unsure("a tied note that no sign in its own bar explains")
        a, b = next((a, b) for a, b in zip(drawn, held) if a[1] != b[1])
        out.append(f"at {where} the note sounds {_ACCIDENTAL.get(a[1], a[1])} by the signs drawn "
                   f"and the reading has it {_ACCIDENTAL.get(b[1], b[1])}")
    elif not event.small and drawn and drawn[0][2] == "percussion" and len(note.nodes) == len(note.heads):
        signs = Counter((h.place, h.accidental) for h in event.heads if h.accidental is not None)
        theirs = Counter((place, accidental_ink._ALTER.get((node.findtext("accidental") or "").strip()))
                         for (place, _alter, _clef), node in zip(note.heads, note.nodes)
                         if node.find("accidental") is not None)
        if signs != theirs:
            raise Unsure("an accidental under a percussion clef")
    return out


# What a number over a group of notes makes of their length.
_PLAYED = {3: Fraction(2, 3), 5: Fraction(4, 5), 6: Fraction(2, 3), 7: Fraction(4, 7),
           9: Fraction(8, 9), 10: Fraction(4, 5), 12: Fraction(2, 3)}


def _power_of_two(value: Fraction) -> bool:
    return value > 0 and 1 in (value.numerator, value.denominator) \
        and not value.numerator & (value.numerator - 1) \
        and not value.denominator & (value.denominator - 1)


def _tuplets(events: Sequence[tuple[Event, Note]], numbers: Sequence[tuple[int, float]],
             space: float) -> None:
    """Every tuplet of the file has its number drawn over its middle, and
    every number drawn counts one.  `events` are those of one voice after the
    other.  Raises `Unsure`: a tuplet the page does not number is not settled
    here."""
    left = list(numbers)
    at = 0
    while at < len(events):
        note = events[at][1]
        if note.actual == 1:
            if note.ratio != 1:
                raise Unsure("a tuplet that could not be read")
            at += 1
            continue
        found = None
        total = Fraction(0)
        for end in range(at, len(events)):
            mine = events[end][1]
            if mine.ratio != note.ratio or mine.stream != note.stream:
                break
            total += events[end][0].length
            a, b = events[at][0], events[end][0]
            middles = ((a.x + b.x) / 2, (a.at + b.at) / 2)      # of the heads, of the stems
            hit = [n for n in left if note.ratio in _ratios(n[0], True)
                   and _power_of_two(total / n[0])
                   and min(abs(n[1] - m) for m in middles) <= 0.8 * space]
            if hit and end > at:
                found = end, hit[0]
                break
        if found is None:
            raise Unsure("a tuplet the original does not number")
        left.remove(found[1])
        at = found[0] + 1
    if left:
        raise Unsure("a number is drawn that counts no tuplet of the reading")


def hold(page: DrawnBar, held: FileBar, metre: tuple[int, int] | None) -> list[str]:
    """What is different between a bar as drawn and as the file has it; []
    where nothing is.  Raises `Unsure` where that cannot be said."""
    space = page.space
    if held.unsure:
        raise Unsure(held.unsure)
    if held.metre is None:
        raise Unsure("the reading has no metre here")
    if metre is not None and metre != held.metre:
        return [f"the original draws {metre[0]}/{metre[1]} and the reading has "
                f"{held.metre[0]}/{held.metre[1]}"]
    big = [e for e in page.events if not e.small]
    notes = _as_stemless([n for n in held.notes if not n.small])
    if any(e.heads for e in big):           # the rest of a voice that is silent all through the bar
        for rest in [e for e in big if _silent(e)]:
            own = next((n for n in notes if n.whole_bar and sum(
                o.stream == n.stream for o in notes) == 1), None)
            if own is not None:
                big = [e for e in big if e is not rest]
                notes = [n for n in notes if n is not own]
    played = sum(len(e.heads) for e in big)
    written = sum(len(n.heads) for n in notes)
    if played != written:
        return [f"the original draws {played} head(s) in this bar and the reading has {written} note(s)"]
    rests = [sum(1 for e in big if e.rest), sum(1 for n in notes if n.rest)]
    if rests[0] != rests[1]:
        if played and rests[0] - rests[1] == sum(
                1 for e in big if e.rest and e.value == "whole" and not e.dots):
            # The rest of a voice that is silent all through the bar, left out
            # of the file: no note is wrong, and it is the same bar after bar.
            raise Unsure("a voice of rest beside another")
        return [f"the original draws {rests[0]} rest(s) in this bar and the reading has {rests[1]}"]
    if len(big) != len(notes):
        raise Unsure("the original's stems and the reading's chords are not the same")

    # One stream of notes after the other: each thing drawn is the file's next.
    streams = sorted({n.stream for n in notes})
    if len(streams) == 1:
        pairs = list(zip(big, sorted(notes, key=lambda n: n.onset)))
        out = [said for event, note in pairs for said in _one(event, note)]
        if out:
            return out
    else:
        said = _other_heads(big, notes)
        if said:
            return said
        pairs = _several(big, notes, space)
    for note in notes:
        printed = None if note.value not in frame._QUARTERS else \
            frame._QUARTERS[note.value] * (2 - Fraction(1, 2 ** note.dots)) * note.ratio
        if printed != note.length and not note.whole_bar:
            raise Unsure("a note of the reading is not as long as its own value")
    if held.keys != {page.key} and any(h[2] != "percussion" for n in notes for h in n.heads):
        raise Unsure("the key signature drawn is not the reading's")
    if len(streams) == 1:
        (start, end), = [s for k, s in enumerate(held.streams) if k == streams[0]]
        if start != 0 or end != held.length:
            raise Unsure("the bar does not fill its metre")
    else:
        _fill(held, notes, pairs, space)
    order = sorted(pairs, key=lambda p: (p[1].stream, p[1].onset))
    _tuplets(order, page.numbers, space)
    small = [sum(1 for e in page.events if e.small), sum(1 for n in held.notes if n.small)]
    if small[0] != small[1]:
        return [f"the original draws {small[0]} small head(s) in this bar and the reading has "
                f"{small[1]} grace note(s)"]
    _graces(page, held, pairs)
    return [f"at {_beat(note.onset)} the original draws {event.strokes or 'no'} stroke(s) of a roll "
            f"and the reading has {note.roll or 'none'}"
            for event, note in pairs if not note.rest and event.strokes != note.roll]


def sounds_drawn(page: DrawnBar, held: FileBar, metre: tuple[int, int] | None
                 ) -> list[tuple[Note, list[int], list[int | None]]]:
    """Where the file's bar is the bar drawn but for what some of its heads
    sound: each such note with what each of its heads sounds by the signs
    drawn (the key drawn and the accidentals before it in the bar), and the
    sign drawn on each head (None where it has none).  [] where
    anything else differs, nothing does, or it cannot be said.

    The drawing is the only witness: a head of the file is given the alter of
    the head drawn at the same place, and the bar so altered must then agree
    with the drawing in every other respect (`hold` says nothing of it).  A
    note tied over a barline is never altered (`_one`), and the key drawn
    must be the file's (`hold`), so a file whose key is another keeps its
    notes and its doubt."""
    big = [e for e in page.events if e.heads and not e.small]
    notes = [n for n in held.notes if n.heads and not n.small]
    if len(big) != len(notes):
        return []
    shape = lambda heads: sorted((p, c) for p, _a, c in heads)        # noqa: E731
    drawn: dict[tuple, list[Event]] = defaultdict(list)
    for event in sorted(big, key=lambda e: e.x):
        drawn[tuple(shape((h.place, h.alter, h.clef) for h in event.heads))].append(event)
    mine: dict[tuple, list[Note]] = defaultdict(list)
    for note in sorted(notes, key=lambda n: (n.onset, n.stream)):
        mine[tuple(shape(note.heads))].append(note)
    if {k: len(v) for k, v in drawn.items()} != {k: len(v) for k, v in mine.items()}:
        return []
    changed, swap = [], {}
    for where, events in drawn.items():
        for event, note in zip(events, mine[where]):
            places = [(p, c) for p, _a, c in note.heads]
            if len(set(places)) != len(places) or any(a is None for _p, a, _c in note.heads):
                return []
            by_place = {(h.place, h.clef): h for h in event.heads}
            alters = [by_place[(p, c)].alter for p, c in places]
            if None in alters:
                return []
            if alters != [a for _p, a, _c in note.heads]:
                if note.held or any(t.get("type") for n in note.nodes for t in n.findall("tie")):
                    return []                # what a tie carries over is not changed here
                changed.append((note, alters, [by_place[(p, c)].accidental for p, c in places]))
                swap[id(note)] = replace(note, heads=[(p, a, c) for (p, _o, c), a in zip(note.heads, alters)])
    if not changed:
        return []
    altered = replace(held, notes=[swap.get(id(n), n) for n in held.notes])
    try:
        if hold(page, altered, metre):
            return []
    except Unsure:
        return []
    return changed


def sounds_apart(page: DrawnBar, held: FileBar) -> tuple[list[str], list[str]]:
    """Where a bar could not be held against the drawing as a whole but its
    heads stand at the places the file's notes do: what the drawing sounds
    that the file does not, and the other way round, by name (C#5).  Empty
    where the places differ, nothing sounds otherwise, a note is tied over a
    barline (what it sounds is carried, not drawn), or the file's key is not
    the key drawn (on a pitched staff)."""
    big = [e for e in page.events if e.heads and not e.small]
    notes = [n for n in held.notes if n.heads and not n.small]
    drawn = Counter((h.place, h.alter, h.clef) for e in big for h in e.heads)
    file = Counter(h for n in notes for h in n.heads)
    if Counter((p, c) for p, _a, c in drawn.elements()) != Counter((p, c) for p, _a, c in file.elements()) \
            or any(a is None or a == 99 for _p, a, _c in [*drawn, *file]):
        return [], []
    # A note tied from the bar before sounds what its tie carries: it and a
    # head drawn at its place are left out of the count.
    for note in notes:
        for head, node in zip(note.heads, note.nodes):
            if "stop" in {t.get("type") for t in node.findall("tie")}:
                file[head] -= 1
                at = next((h for h in drawn if h[0] == head[0] and h[2] == head[2] and drawn[h] > 0), None)
                if at is None:
                    return [], []
                drawn[at] -= 1
    drawn, file = +drawn, +file
    if held.keys != {page.key} and any(c != "percussion" for _p, _a, c in file):
        return [], []

    def name(place: int, alter: int, clef: str) -> str:
        middle = _MIDDLE.get(clef)
        sign = {0: "", 1: "#", -1: "b", 2: "##", -2: "bb"}.get(alter, "?")
        return "?" if middle is None else f"{_LETTERS[(middle + place) % 7]}{sign}{(middle + place) // 7}"

    return ([name(*h) for h in sorted((drawn - file).elements())],
            [name(*h) for h in sorted((file - drawn).elements())])


def _as_stemless(notes: Sequence[Note]) -> list[Note]:
    """Whole notes that start together as one: they have no stem, and which
    voice each is in is nowhere on the page."""
    out: list[Note] = []
    for note in notes:
        host = None if note.rest or note.value != "whole" else next(
            (k for k, n in enumerate(out) if n.value == "whole" and not n.rest
             and (n.onset, n.length, n.dots) == (note.onset, note.length, note.dots)), None)
        if host is None:
            out.append(note)
        else:
            out[host] = replace(out[host], heads=out[host].heads + note.heads,
                                nodes=out[host].nodes + note.nodes)
    return out


def _other_heads(big: Sequence[Event], notes: Sequence[Note]) -> list[str]:
    """Where the file has several voices: the heads drawn that it has not,
    and its own that are not drawn, whatever time each has."""
    def name(place: int, alter: int, clef: str, value: str, dots: int) -> str:
        middle = _MIDDLE.get(clef)
        sign = {0: "", 1: "#", -1: "b", 2: "##", -2: "bb"}.get(alter, "?")
        where = "?" if middle is None else \
            f"{_LETTERS[(middle + place) % 7]}{sign}{(middle + place) // 7}"
        return f"{'dotted ' * dots}{value} {where}"

    page = Counter((h.place, h.alter, h.clef, e.value, e.dots) for e in big for h in e.heads)
    file = Counter((*h, n.value, n.dots) for n in notes for h in n.heads)
    if page == file:
        return []
    lost = ", ".join(name(*one) for one in sorted((page - file).elements(), key=str)[:4])
    more = ", ".join(name(*one) for one in sorted((file - page).elements(), key=str)[:4])
    return [f"the original draws {lost} where the reading has {more}"]


def _several(big: Sequence[Event], notes: Sequence[Note], space: float
             ) -> list[tuple[Event, Note]]:
    """Pair what is drawn with the file's notes where the file has them in
    more than one voice: the same things at each time, the times from left to
    right.  Raises `Unsure` where they do not pair off."""
    whole = [n for n in notes if n.whole_bar]
    if whole:
        raise Unsure("a voice of rest beside another")
    times: dict[Fraction, list[Note]] = defaultdict(list)
    for note in notes:
        times[note.onset].append(note)
    left, pairs = sorted(big, key=lambda e: e.x), []
    edge = None
    for onset in sorted(times):
        mine, left = left[:len(times[onset])], left[len(times[onset]):]
        free = list(mine)
        for note in times[onset]:
            hit = [e for e in free if not _one(e, note)]
            if not hit:
                raise Unsure("the voices could not be told apart")
            pairs.append((hit[0], note))
            free = [e for e in free if e is not hit[0]]
        heads = [e.x for e in mine]
        if max(heads) - min(heads) > 1.5 * space or edge is not None \
                and min(heads) - edge < 0.9 * space:
            raise Unsure("what is drawn under what is not certain")
        edge = max(heads)
    return pairs


def _fill(held: FileBar, notes: Sequence[Note], pairs: Sequence[tuple[Event, Note]],
          space: float) -> None:
    """Every note's time is forced by what is drawn: it follows the notes
    before it in a voice that starts at the bar's start, or stands under a
    note that does."""
    sure: set[Fraction] = set()
    streams = {k: s for k, s in enumerate(held.streams) if any(n.stream == k for n in notes)}
    if not any(s == (0, held.length) for s in streams.values()):
        raise Unsure("no voice fills the metre")
    for k, (start, end) in streams.items():
        if end > held.length:
            raise Unsure("the bar does not fill its metre")
        if start == 0 and end == held.length:
            sure.update(n.onset for n in notes if n.stream == k)
    for k, (start, end) in streams.items():
        if (start, end) != (0, held.length) and (
                start != 0 and start not in sure or end != held.length and end not in sure):
            raise Unsure("a voice starts or ends where nothing else stands")


def _graces(page: DrawnBar, held: FileBar, pairs: Sequence[tuple[Event, Note]]) -> None:
    """The small heads stand before the notes the file has them before."""
    small = [e for e in page.events if e.small]
    graces = [n for n in held.notes if n.small]
    if not small:
        return
    alone = [n for n in held.notes if n.whole_bar and id(n) not in {id(m) for _e, m in pairs}]
    if len({n.stream for n in held.notes if not any(n is a for a in alone)}) > 1:
        raise Unsure("grace notes in a bar of two voices")
    for event, note in zip(small, graces):
        if _one(event, note):
            raise Unsure("the small heads are not the reading's grace notes")
    where = {id(n): e for e, n in pairs}
    after = None
    row = iter(small)
    for note in (n for n in held.notes if not any(n is a for a in alone)):
        if note.small:
            event = next(row)
            if after is not None and event.x <= after:
                raise Unsure("the small heads are not the reading's grace notes")
            after = event.x
        else:
            x = where[id(note)].x
            if after is not None and x <= after:
                raise Unsure("the small heads are not the reading's grace notes")
            after = x


# ----------------------------------------------------------- the whole piece

@dataclass
class Verdict:
    """What the drawing says of one measure of the file."""

    part: str
    staff: int
    measure: int
    page: int
    what: str
    why: list[str] = field(default_factory=list)


def _ottava(line: ruled.Line, layer: vector.Layer,
            seen: Sequence[tuple[str, Sequence[float]]]) -> bool:
    """Something over or under the line says it is played an octave off."""
    space = line.space
    top, bottom = line.top - 8 * space, line.bottom + 8 * space
    if any(name.startswith("octave") and top <= (box[1] + box[3]) / 2 <= bottom
           for name, box in seen):
        return True
    near = sorted((g for g in layer.glyphs if top <= g.y <= bottom), key=lambda g: (g.y, g.x))
    for a, b in zip(near, near[1:]):
        if a.text in "85" and b.text in "vmb" and abs(a.y - b.y) < space \
                and 0 <= b.x - a.x <= 2.5 * space:
            return True
    return False


def _file_lines(part: ET.Element, first: int, measures: int) -> list[list[int]]:
    """A page's measures as the file breaks them into lines."""
    out: list[list[int]] = []
    found = part.findall("measure")
    for index in range(first, first + measures):
        node = found[index].find("print")
        if not out or node is not None and "yes" in (node.get("new-system"),
                                                     node.get("new-page")):
            out.append([])
        out[-1].append(index)
    return out


def _given(lines: Sequence[ruled.Line], held: Sequence[FileBar], part: ET.Element, span
           ) -> dict[int, tuple[int, ...]]:
    """id(printed bar) -> the file's measures it is, where the page and the
    file hold as many: line by line where the file's lines are the page's,
    over the whole page otherwise.  A rest of N bars has to be one in both."""
    def lay(bars: Sequence[ruled.Bar], indices: Sequence[int]) -> dict[int, tuple[int, ...]]:
        if any(bar.count is None for bar in bars) \
                or sum(bar.count for bar in bars) != len(indices):
            return {}
        out, at = {}, 0
        for bar in bars:
            mine = tuple(indices[at:at + bar.count])
            if bar.count != held[mine[0]].rests and (bar.count > 1 or held[mine[0]].rests > 1):
                return {}
            out[id(bar)] = mine
            at += bar.count
        return out

    whole = lay([bar for line in lines for bar in line.bars],
                range(span.first_measure, span.first_measure + span.measures))
    if whole:
        return whole
    rows = _file_lines(part, span.first_measure, span.measures)
    out = {}
    if len(rows) != len(lines):
        # A line whose staff was not found (words close over it, on an
        # engraved snare piece) put every line of the page out of step.
        # A line is still the file's line that starts at the number printed
        # at its head, where the next line's printed number says it holds
        # the bars drawn on it, and the file's line holds them too.
        found = part.findall("measure")
        starts = {found[row[0]].get("number"): row for row in rows}
        for k, line in enumerate(lines):
            row = starts.get(str(line.number)) if line.number is not None else None
            after = lines[k + 1].number if k + 1 < len(lines) else None
            if row is None or any(bar.count is None for bar in line.bars) or (
                    after is not None and after != line.number + sum(bar.count for bar in line.bars)) \
                    or after is None and k + 1 < len(lines):
                continue
            out.update(lay(line.bars, row))
        return out
    for line, row in zip(lines, rows):
        out.update(lay(line.bars, row) or _ends(line.bars, row, held))
    return out


def _ends(bars: Sequence[ruled.Bar], indices: Sequence[int], held: Sequence[FileBar]
          ) -> dict[int, tuple[int, ...]]:
    """id(printed bar) -> the file's measures it is, for a line the page and
    the file do not hold alike: from the line's start up to the first place
    they part, and from its end back to the last.  Each end is held by the
    line break, so a bar there is the file's whatever happened between.
    Where the file holds as many bars as the page, they part at a rest of
    another count.  Where it holds fewer, only at a bar of the file longer
    than its metre, one for each bar it lacks: two printed bars run into one.
    A file with more bars, or fewer with no such bar, is not lined up at all
    (a bar lost from the middle leaves no mark on either side).

    The owner's second part: a line whose rest of 3 bars the reading held
    as a bar of rest and a rest of 3 (the bar after it lost) was left out
    whole, and with it bar 562, a triplet that had lost its middle head; and
    the line where 598 and 599 were read as one bar of 17/4, with 597 on it,
    which had lost a head of its triplet."""
    if any(bar.count is None for bar in bars):
        return {}
    units: list[tuple[int, ...]] = []
    at = 0
    while at < len(indices):
        n = max(held[indices[at]].rests, 1)
        units.append(tuple(indices[at:at + n]))
        at += n
    over = [k for k, unit in enumerate(units) if len(unit) == 1 and held[unit[0]].length
            and any(end > held[unit[0]].length for _start, end in held[unit[0]].streams)]
    page, file = sum(bar.count for bar in bars), len(indices)
    if page == file:
        stops: set[int] = set()
    elif file < page and over and len(over) == page - file:
        stops = set(over)
    else:
        return {}

    def same(bar: ruled.Bar, k: int) -> bool:
        unit = units[k]
        return k not in stops and len(unit) == bar.count and held[unit[0]].rests == max(bar.count, 1) \
            and (bar.count == 1 or held[unit[0]].rests > 1)

    out: dict[int, tuple[int, ...]] = {}
    front = 0
    while front < min(len(bars), len(units)) and same(bars[front], front):
        out[id(bars[front])] = units[front]
        front += 1
    back = 1
    while back <= min(len(bars), len(units)) - front and same(bars[-back], len(units) - back):
        out[id(bars[-back])] = units[-back]
        back += 1
    return out


@dataclass
class Printed:
    """A printed bar with the file's measures it is: read (`page`), a rest of
    several bars (`count`), or not read and why."""

    indices: tuple[int, ...]
    number: int                             # of the page
    count: int = 1
    page: DrawnBar | None = None
    metre: tuple[int, int] | None = None    # the one the page has in force, where it is known
    why: str = ""
    clef: str | None = None                 # in force at its first note or rest, where it is certain
    turns: bool = False                     # the clef changes between its notes
    line: ruled.Line | None = None
    bar: ruled.Bar | None = None


def _apart(layer: vector.Layer, count: int) -> vector.Layer:
    """The layer with each barline that runs through all `count` staves of a
    system drawn once on every one of them, as a part of one staff draws it
    and `ruled` counts it."""
    found = ruled.staves(layer)
    if count == 1 or not found or len(found) % count:
        return layer
    runs: list[vector.Stroke] = []
    for s in sorted(ruled._upright(layer), key=lambda s: (round(s.x0, 0), s.y0)):
        last = runs[-1] if runs else None
        if last is not None and abs(last.x0 - s.x0) <= 0.15 * layer.scale \
                and s.y0 <= last.y1 + 0.5 * layer.scale:
            runs[-1] = vector.Stroke(last.x0, last.y0, last.x1, max(last.y1, s.y1), last.width)
        else:
            runs.append(s)
    strokes = list(layer.strokes)
    for at in range(0, len(found), count):
        system = found[at:at + count]
        slack = 0.3 * system[0].space
        for s in runs:
            if abs(s.y0 - system[0].top) <= slack and abs(s.y1 - system[-1].bottom) <= slack:
                strokes += [vector.Stroke(s.x0, line.top, s.x0, line.bottom, s.width)
                            for line in system]
    return replace(layer, strokes=strokes)


def _lines(page: int, layer: vector.Layer, count: int, known: Mapping[Key, int],
           classes: Mapping[Key, str]) -> list[ruled.Line]:
    """The staves of a page with their bars; [] where they are no systems of
    `count` staves with as many bars on each."""
    out = ruled.read(page, _apart(layer, count), known, classes)
    if len(out) % count or any(
            len({len(line.bars) for line in out[at:at + count]}) > 1
            for at in range(0, len(out), count)):
        return []
    return out


def _share(layer: vector.Layer, lines: Sequence[ruled.Line], count: int, signs: Signs
           ) -> dict[int, list[vector.Glyph]]:
    """id(line) -> the characters that are its own: those nearest it, but a
    head between two staves of a system belongs to the one its ledger lines
    lead to, and what stands level with such a head goes with it.  A dot goes
    with the head before it: that of a note six spaces over its staff was
    nearer the line above."""
    out: dict[int, list[vector.Glyph]] = defaultdict(list)
    moved: list[tuple[vector.Glyph, ruled.Line]] = []
    rest: list[vector.Glyph] = []
    ledgers = [s for s in layer.strokes if abs(s.y1 - s.y0) < 0.05 * layer.scale]

    def between(mark: vector.Glyph) -> tuple[ruled.Line, ruled.Line] | None:
        for k, (a, b) in enumerate(zip(lines, lines[1:])):
            if (k + 1) % count and a.bottom + 0.7 * a.space < mark.y < b.top - 0.7 * b.space:
                return a, b
        return None

    for mark in layer.marks if lines else ():
        pair = between(mark) if count > 1 else None
        if pair is None or signs.names.get(mark.key) not in _HEADS:
            rest.append(mark)
            continue
        middle = (mark.x + mark.right) / 2
        leads = [line for line, y in ((pair[0], pair[0].bottom + pair[0].space),
                                      (pair[1], pair[1].top - pair[1].space))
                 if any(s.x0 <= middle <= s.x1 and s.length <= 5 * line.space
                        and abs(s.y0 - y) <= 0.15 * line.space for s in ledgers)]
        for line in leads if len(leads) == 1 else pair:      # on both: neither bar will agree
            moved.append((mark, line))
            out[id(line)].append(mark)
    def nearest(mark: vector.Glyph) -> ruled.Line:
        return min(lines, key=lambda one: abs(one.y - mark.y))

    heads = [h for h in rest if signs.names.get(h.key) in _HEADS]
    for mark in rest:
        if signs.names.get(mark.key) == "dot" and not between(mark):
            line = nearest(mark)
            before = [h for h in heads if abs(h.y - mark.y) <= 0.7 * line.space
                      and 0 <= mark.x - h.right <= 1.5 * line.space]
            line = nearest(max(before, key=lambda h: h.x)) if before else line
            if abs(line.y - mark.y) <= 9 * line.space:
                out[id(line)].append(mark)
            continue
        level = [(abs(mark.x - head.x), k) for k, (head, line) in enumerate(moved)
                 if abs(head.y - mark.y) <= 0.7 * line.space
                 and abs(head.x - mark.x) <= 4 * line.space] if between(mark) else []
        line = moved[min(level)[1]][1] if level else \
            nearest(mark)
        if abs(line.y - mark.y) <= 9 * line.space:
            out[id(line)].append(mark)
    return out


def read(tree: ET.ElementTree, spans: Sequence, layers: Mapping[int, vector.Layer],
         boxes: Mapping[int, Sequence[tuple[str, Sequence[float]]]], every: bool = False
         ) -> dict[int, list[Printed]]:
    """Staff of the file (from 0) -> every bar the drawn pages print on it
    that is given to a measure of the file; with `every`, those given none too."""
    staves = witness._staves(tree)
    if not staves or not layers:
        return {}
    known, classes = ruled.digits(layers, boxes), ruled.classes_of(layers, boxes)
    signs = learn(layers, boxes, known)
    if not signs.fonts:
        return {}
    pages: list[tuple[ruled.Line, vector.Layer, list]] = []
    of_page: dict[int, list] = {}
    for number, layer in layers.items():
        lines = _lines(number, layer, len(staves), known, classes)
        near = _share(layer, lines, len(staves), signs)
        of_page[number] = [(line, layer, [(bar, [
            m for m in near[id(line)]
            if bar.x0 - 0.3 * line.space <= m.x < bar.x1 - 0.3 * line.space])
            for bar in line.bars]) for line in lines]
        pages += of_page[number]
    learn_flags(pages, signs, boxes)
    _rare_flags(pages, signs)
    out: dict[int, list[Printed]] = {}
    for row, (part, staff) in enumerate(staves):
        held = file_bars(part, staff)
        out[row] = []
        metre: tuple[int, int] | None = None
        for span in spans:
            if span.page not in of_page:
                metre = None
                continue
            rows = of_page[span.page][row::len(staves)]
            given = _given([line for line, _layer, _bars in rows], held, part, span)
            for line, layer, bars in rows:
                state = State()
                octave = _ottava(line, layer, boxes.get(span.page) or ())
                for k, (bar, marks) in enumerate(bars):
                    metre = None if bar.unread else bar.metre or metre
                    one = Printed(given.get(id(bar), ()), span.page, bar.count or 0, metre=metre,
                                  line=line, bar=bar)
                    state.opens, state.changes = state.clef, False
                    try:
                        page = read_bar(bar, line, layer, marks, signs, state, k == 0)
                        one_value(page, metre)
                        one.page = page
                        one.page.cue = _is_cue(one.page, signs)
                        if not page.cue:
                            _in_time(page, metre)
                        if octave:
                            raise Unsure("the line is played an octave from where it is written")
                    except Unsure as unsure:
                        one.why = str(unsure)
                    one.clef, one.turns = state.opens, state.changes
                    if one.count != 1 and any(
                            signs.names.get(m.key) in _HEADS
                            and m.font in signs.fonts for m in marks):
                        one.count = 0
                        one.why = "notes are drawn under the count of a rest"
                    if every and not one.indices:
                        out[row].append(one)
                    elif one.indices:
                        before = next((o for o in reversed(out[row]) if o.indices), None)
                        if before is not None and before.indices[-1] + 1 == one.indices[0]                                 and not one.why and not before.why:
                            _tied(one, before, layer)
                        out[row].append(one)
    return out


def _tied(one: "Printed", before: "Printed | None", layer: vector.Layer) -> None:
    """A note tied over from the bar before sounds what it did there: an
    accidental is not drawn again.  The bow that arrives at it says so."""
    if before is None or before.page is None or one.page is None:
        return
    last = max((e for e in before.page.events if not e.rest and not e.small), key=lambda e: e.x, default=None)
    first = min((e for e in one.page.events if not e.rest and not e.small), key=lambda e: e.x, default=None)
    if last is None or first is None or any(e.rest and e.x < first.x and not _silent(e) for e in one.page.events) \
            or any(e.rest and e.x > last.x and not _silent(e) for e in before.page.events):
        return
    space = one.page.space
    sounding = sorted((e for e in one.page.events if not e.rest and not e.small), key=lambda e: e.x)
    for event in sounding:                  # and on from note to note as long as it is tied
        tied = False
        for head in event.heads:
            held = next((h for h in last.heads if h.place == head.place and h.clef == head.clef), None)
            if held is None or head.accidental is not None or not any(
                    -2.5 * space <= c.x1 - head.mark.x <= max(0.8 * space, head.mark.right - head.mark.x) and abs(c.y1 - head.mark.y) <= 1.6 * space
                    and c.x0 < head.mark.x - space for c in layer.curves):
                continue
            head.alter, tied = held.alter, True
        if not tied or any(e.rest and not _silent(e) and e.x > event.x for e in one.page.events):
            return
        last = event


def judge(one: Printed, held: Sequence[FileBar]) -> tuple[str, list[str]]:
    """(what, why) the drawing says of the file's measures for a printed bar."""
    if one.count != 1:
        if not one.count:
            return UNCHECKED, [one.why or "a number over the bar is not read"]
        if all(note.rest for index in one.indices for note in held[index].notes):
            return AGREES, []
        return UNCHECKED, ["the reading has notes in a rest of several bars"]
    if one.why or one.page is None:
        return UNCHECKED, [one.why]
    if not one.page.events:
        return UNCHECKED, ["nothing is drawn in the bar"]
    try:
        found = hold(one.page, held[one.indices[0]], one.metre)
    except Unsure as unsure:
        return UNCHECKED, [str(unsure)]
    return (DIFFERS, found) if found else (AGREES, [])


def _again(index: int, held: Sequence[FileBar], base: int | None, said: str) -> tuple[str, list[str]]:
    """(what, why) of a bar that prints only the sign repeating the bar before:
    the notes of the last bar with no sign again, and as sure as that bar
    (`base`, of which the drawing said `said`).  A copy of the bar two before
    is a sign of more bars (`two_slashes`): not judged."""
    def notes(k: int) -> list:
        return [(n.onset, n.length, n.rest, n.heads, n.roll) for n in held[k].notes]

    if base is None or not any(not n.rest for n in held[base].notes):
        return UNCHECKED, [AGAIN]
    if notes(index) == notes(base):
        return (AGREES, []) if said == AGREES else (UNCHECKED, ["the bar it repeats could not be checked"])
    if base and notes(index) == notes(base - 1):
        return UNCHECKED, [AGAIN]
    return DIFFERS, ["the original prints only the sign that repeats the bar before, and the reading "
                     "has other notes than that bar"]


def check(tree: ET.ElementTree, spans: Sequence, layers: Mapping[int, vector.Layer],
          boxes: Mapping[int, Sequence[tuple[str, Sequence[float]]]]) -> list[Verdict]:
    """What the drawing says of every measure of the file that stands on a
    drawn page, where the page and the file hold as many bars."""
    out = []
    staves = witness._staves(tree)
    for row, printed in read(tree, spans, layers, boxes).items():
        part, staff = staves[row]
        held = file_bars(part, staff)
        after: int | None = None
        base: tuple[int | None, str] = (None, "")       # the last bar with no sign, and what was said of it
        for one in printed:
            what, why = judge(one, held)
            if one.indices and one.indices[0] != after:     # bars between that no printed bar was given to
                base = None, ""
            after = one.indices[-1] + 1 if one.indices else None
            if one.why == AGAIN and len(one.indices) == 1:
                what, why = _again(one.indices[0], held, *base)
            elif one.why != AMONG:
                base = (one.indices[-1], what) if one.indices else (None, "")
            out += [Verdict(part.get("id") or "", staff, index, one.number, what, why)
                    for index in one.indices]
    return out


# -------------------------------------------------------- what it answers

# The doubts about which notes a bar holds and how long they are.  Held
# against the names of the modules that make them in `tests/test_confirm.py`.
DIFFERING = ("engines-differ", "second-reading-differs", "readings-disagree")
RHYTHM = "rhythm-as-printed"
SAW = "detections-differ"
VOICES = ("voice-rests-alone", "rest-and-notes")
HEADS, ROLL = "head-not-read", "roll-not-written"
FLICKER = "signature-flicker"               # of a clef: no bar is confirmed under another than the one drawn
DRAWN = "drawing-differs"                   # a bar the drawing contradicts and nothing else doubts
# What the detector saw that this reads again; a fermata or a clef's octave
# figure is the same kind of doubt and is not about notes.
_OF_NOTES = re.compile(r"different notes here|writes a tuplet in this bar|saw a tuplet")
_BARS = re.compile(r"this file has (\d+) bars of rest here")
_BEFORE = re.compile(r" has \d+ bar\(s\) just before this one")
# A bar of notes cut out of the rest the reading ran it into (`transcribe._cut_doubts`):
# what it says is lost from the bar, the drawing answers where it confirms the bar.
_CUT_FROM_REST = re.compile(r"were read in the bar of the rest (?:before|after) it")


def _answers(kind: str, detail: str) -> bool:
    return kind in (*DIFFERING, RHYTHM, *VOICES, HEADS, ROLL) or kind == FLICKER and detail.startswith("the clef ")         or kind == SAW and bool(_OF_NOTES.search(detail))         or kind == "bar-count" and bool(_CUT_FROM_REST.search(detail))


def _bars_of(doubt) -> list[int]:
    """The measures a doubt speaks of: its own, all of a rest it calls N bars
    long, and the one before where it says bars are missing between them."""
    many = _BARS.search(doubt.detail)
    last = doubt.measure + (int(many.group(1)) if many else 1)
    first = doubt.measure - (1 if _BEFORE.search(doubt.detail) and doubt.measure else 0)
    return list(range(first, last))


def settle(doubts: Sequence, verdicts: Sequence[Verdict], numbers: Mapping[str, Sequence[str]]
           ) -> tuple[list[dict], set[tuple[str, int]]]:
    """Answer the doubts the drawing answers, in place.

    Resolved: an open doubt about a bar's notes whose every bar, on every
    staff it may mean, is confirmed.  What it offers stays in it.  Left open:
    everything else, and where the drawing contradicts the file the first
    open doubt on the bar says what is different and is marked for the top of
    the review order (`review`).  Returns (a doubt for each contradicted bar
    that had none, the measures confirmed on every staff)."""
    of: dict[tuple[str, int], dict[int, Verdict]] = defaultdict(dict)
    staves: dict[str, set[int]] = defaultdict(set)
    for one in verdicts:
        of[one.part, one.measure][one.staff] = one
        staves[one.part].add(one.staff)

    def agrees(part: str, measure: int, staff: int | None) -> bool:
        mine = of.get((part, measure), {})
        wanted = [staff] if staff is not None else staves.get(part, ())
        return bool(wanted) and all(s in mine and mine[s].what == AGREES for s in wanted)

    for doubt in doubts:
        if not doubt.resolved and doubt.part is not None and doubt.measure is not None \
                and _answers(doubt.kind, doubt.detail) \
                and all(agrees(doubt.part, m, doubt.staff) for m in _bars_of(doubt)):
            doubt.resolved = RESOLVED
    fresh = []
    rank = (*DIFFERING, HEADS, RHYTHM, SAW, *VOICES)
    for one in verdicts:
        if one.what != DIFFERS:
            continue
        mine = [d for d in doubts if not d.resolved and d.kind in rank and d.part == one.part
                and d.measure == one.measure and d.staff in (None, one.staff)]
        said = "; ".join(one.why[:3]) + (f"; and {len(one.why) - 3} more" if len(one.why) > 3
                                         else "")
        if mine:
            first = min(mine, key=lambda d: rank.index(d.kind))
            first.drawing_differs = True
            if first.kind != HEADS:
                first.detail += f"; the original's own drawing differs from the reading: {said}"
            continue
        names = numbers.get(one.part) or ()
        fresh.append({
            "kind": DRAWN,
            "detail": "this bar was read from the original's own drawing and the reading has another: "
                      + said,
            "page": one.page, "part": one.part,
            "staff": one.staff if len(staves[one.part]) > 1 else None, "measure": one.measure,
            "number": names[one.measure] if one.measure < len(names) else None,
            "suggestions": ["compare this bar with the original"], "drawing_differs": True})
    return fresh, {key for key in of if agrees(*key, None)}
