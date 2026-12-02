"""Each accent, dot, tie, slur, grace note and rolled chord of a key held
against a file's: right bar, right beat, right sign.

    python tools/signs.py work/dev45-rr5 [--tag clean] [--list] [--pieces]
    python tools/signs.py --key truth.musicxml --file read.musicxml [--list]

`tools/marks.py` counts these by the bar and cannot see an accent on the grace
note before its note.  Here each has the beat and the place on the staff of
its note, and is judged as `tools/dynamics.py` judges a dynamic: right, at
another beat or note (`beat`), another sign there (`mark`), in the next bar,
missing, or invented.  A grace note's label has its value and whether it has a
slash; a slur is counted by its two ends.
"""
from __future__ import annotations

import argparse
import sys
from collections import Counter
from fractions import Fraction
from pathlib import Path
from xml.etree import ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parent))

import dynamics as beats  # noqa: E402

from sheeets import rhythm  # noqa: E402

SORTS = ("articulation", "tie", "slur", "grace", "roll-up")


def finder(sort: str):
    """The signs of one sort in a part, each as ((beat, grace notes before it,
    steps of its note), name), bar by bar."""
    def labels(note: ET.Element):
        if sort == "articulation":
            return [child.tag for child in note.findall("notations/articulations/*")]
        if sort in ("tie", "slur"):
            return [tie.get("type", "") for tie in note.findall(
                "notations/" + ("tied" if sort == "tie" else "slur"))]
        if sort == "grace":
            grace = note.find("grace")
            return [] if grace is None else [
                (note.findtext("type") or "?") + (" slashed" if grace.get("slash") == "yes" else "")]
        return ["arpeggio " + (mark.get("direction") or "plain")
                for mark in note.findall("notations/arpeggiate")]

    def find(part: ET.Element):
        out, divisions = [], Fraction(1)
        for measure in part.findall("measure"):
            at, found, start, graces, place = Fraction(0), [], Fraction(0), 0, 0
            for child in measure:
                if child.tag == "attributes" and child.find("divisions") is not None:
                    divisions = beats._number(child, "divisions") or divisions
                elif child.tag == "backup":
                    at -= beats._number(child, "duration") / divisions
                elif child.tag == "forward":
                    at += beats._number(child, "duration") / divisions
                elif child.tag == "note":
                    grace = child.find("grace") is not None
                    if child.find("chord") is None:
                        start = at
                        if grace:
                            graces += 1
                            place = graces - 100
                        else:
                            graces, place = 0, 0
                            at += beats._number(child, "duration") / divisions
                    if child.find("rest") is None:
                        # a chord's accent is written on whichever of its notes
                        low = 0 if sort == "articulation" else rhythm._height(child) or 0
                        for name in labels(child):
                            mark = (Place(start, place, low), name)
                            if sort != "articulation" or mark not in found:
                                found.append(mark)
            out.append(found)
        return out
    return find


class Place(tuple):
    """(beat, grace notes before it, steps), said as its beat."""

    def __new__(cls, *of):
        return super().__new__(cls, of)

    def __float__(self):
        return float(self[0])


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("workdir", type=Path, nargs="?")
    ap.add_argument("--tag", default="clean")
    ap.add_argument("--pieces", action="store_true", help="figures for every piece")
    ap.add_argument("--list", action="store_true", help="every sign that is not right")
    ap.add_argument("--key", type=Path)
    ap.add_argument("--file", type=Path)
    args = ap.parse_args()
    if args.workdir:
        pairs = [(folder.name, folder / "truth.musicxml", folder / f"two-{args.tag}.musicxml")
                 for folder in sorted(args.workdir.iterdir())
                 if (folder / f"two-{args.tag}.musicxml").exists()]
    else:
        pairs = [(args.file.stem, args.key, args.file)]
    total = {sort: Counter() for sort in SORTS}
    for name, key, read in pairs:
        trees = ET.parse(key), ET.parse(read)
        for sort in SORTS:
            found = beats.held_against(*trees, finder(sort))
            counted = Counter(kind for kind, _what in found)
            total[sort] += counted
            if args.pieces and counted:
                print(beats.line(f"{name} {sort}", counted))
            if args.list:
                for kind, what in found:
                    if kind != "right":
                        print(f"{name} {sort} {kind}: {what}")
    for sort in SORTS:
        print(beats.line(sort, total[sort]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
