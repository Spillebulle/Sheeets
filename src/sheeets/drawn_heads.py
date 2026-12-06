"""A circle with a cross in it, as a drawn page draws it.

A suspended cymbal's long notes are often printed with this head.  The
detector boxes it as a whole or a half note's and the file has a plain one.
`drawn.write_heads` gives each character a shape from the picture the engines
read, where the cross in the ring is a blot, and leaves hollow heads alone.
Here the character is drawn again large (`vector.closer`) and looked at.

Pure functions over a tree, the pages' readings, their layers and `look`.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Callable, Mapping, Sequence
from xml.etree import ElementTree as ET

import numpy as np

from . import drawn, drawn_rolls, noteheads, places, vector, witness

CIRCLED = "circle-x"
ALIKE, FEWEST = 0.8, 2         # this much of a character's places, of at least this many


def circled_cross(grey: np.ndarray) -> bool:
    """Whether the picture of one head's box shows a ring with a cross in it.

    Half way out from the middle there is an arm in each quarter and white
    straight above and below the middle, and round it all a ring.  What lies
    level with the middle is not looked at: a staff line or a ledger line
    goes through there.  (A half note's hole leaves ink in two quarters, a
    stroke through a ring is two, and a hollow diamond has none near the
    middle.)"""
    ink = grey < 128
    rows, columns = ink.shape
    if rows < 16 or columns < 16:
        return False
    angles = np.arange(0, 360, 3)
    cos, sin = np.cos(np.radians(angles)), np.sin(np.radians(angles))

    def at(out: float) -> np.ndarray:
        y = np.clip(np.round((1 + out * sin) * (rows - 1) / 2).astype(int), 0, rows - 1)
        x = np.clip(np.round((1 + out * cos) * (columns - 1) / 2).astype(int), 0, columns - 1)
        return ink[y, x]

    ring = np.any([at(out) for out in np.arange(0.62, 1.01, 0.03)], axis=0)
    inside, near, quarter = at(0.5), at(0.3), angles % 90
    from_level = np.minimum(angles % 180, 180 - angles % 180)
    return bool(at(0.0).all() and ring.mean() >= 0.9
                and not inside[np.abs(from_level - 90) <= 6].any()
                and all(one[(angles // 90 == q) & (from_level >= 27) & (quarter > 0)].any()
                        for q in range(4) for one in (inside, near)))


def characters(sightings: Mapping[tuple, Sequence[tuple]], look: Callable) -> set:
    """The characters that are a circled cross, of those the reading has a
    hollow head for.  `sightings`: character -> (page, glyph, that head's box)."""
    out = set()
    for key, seen in sightings.items():
        if len(seen) < FEWEST:
            continue
        offsets = np.median([[b[0] - g.x, b[1] - g.y, b[2] - g.x, b[3] - g.y]
                             for _page, g, b in seen], axis=0)
        alike = sum(circled_cross(look(page, *drawn._box_of(g, offsets)))
                    for page, g, _box in seen)
        if alike >= ALIKE * len(seen):
            out.add(key)
    return out


def as_printed(tree: ET.ElementTree, spans: Sequence, readings: Mapping[int, dict],
               layers: Mapping[int, vector.Layer], look: Callable) -> list[dict]:
    """Give each note whose head is drawn as a circled cross that head.
    Changes `tree` (`<notehead>` only); one resolved doubt a bar."""
    staves = witness._staves(tree)
    if not staves:
        return []
    divisions = {id(part): noteheads._divisions(part) for part, _n in staves}
    measures = {id(part): part.findall("measure") for part, _n in staves}
    sightings: dict[tuple, list] = defaultdict(list)
    where: dict[tuple, list] = defaultdict(list)
    for span in spans:
        layer = layers.get(span.page)
        if layer is None:
            continue
        for bar, token in drawn_rolls._heads(places.on_page(tree, span, readings.get(span.page))):
            if str(witness._value(token, "cls"))[len("note_"):] not in drawn_rolls.HOLLOW:
                continue
            x1, y1, x2, y2 = token["box"]
            inside = [g for g in layer.glyphs if x1 - 3 <= g.x <= (x1 + x2) / 2
                      and y1 <= g.y <= y2]
            if len(inside) == 1:
                sightings[inside[0].key].append((span.page, inside[0], token["box"]))
                where[inside[0].key].append((span.page, bar, token))
    changed: dict[tuple, int] = defaultdict(int)
    bars = {}
    for key in characters(sightings, look):
        for page, bar, token in where[key]:
            measure = measures[id(staves[bar.row][0])][bar.index]
            note = drawn_rolls._note_at(measure, staves, divisions, bar, token)
            if note is None or noteheads._head(note) == CIRCLED:
                continue
            noteheads._set_head(note, CIRCLED)
            note.find("notehead").attrib.pop("filled", None)
            changed[(page, bar.index, bar.row)] += 1
            bars[(page, bar.index, bar.row)] = bar
    return [{**drawn_rolls._where(staves, bars[at], at[0]), "kind": drawn.HEADS,
             "suggestions": [], "resolved": drawn.HEADS_DRAWN,
             "detail": f"the original draws {n} head(s) here as a circle with a cross in it, and the "
                       "reading had another head there; written as drawn"}
            for at, n in sorted(changed.items())]
