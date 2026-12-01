"""How many of a key's multi-bar rests reached the file with their count.

    python tools/rests.py work/dev45-base [--tag clean] [--pieces]

LilyPond prints a rest of several bars as one bar with a number over it (the
benchmark's source sets `skipBars`): old block signs up to ten bars, a thick
line beyond.  `notes.compare` does not count rests, so a file can score well
with a rest of fourteen bars written as one.

What the page prints is taken from the engraver's source (`truth.ly`,
`R1*7`): `musicxml2ly` joins a run of whole-bar rests into one whether or
not the key marks it `<multiple-rest>`, so the key's own marks are a part of
them only.  The counts printed, in order, are held against the counts of the
file's `<multiple-rest>`s, in order, and the longest run of them the two
share is "written with the count"; with it the measures the key and the file
hold in all, which is what a wrong count costs: every bar after a rest
written short is numbered too low.
"""
from __future__ import annotations

import argparse
import sys
from collections import Counter
from pathlib import Path
from xml.etree import ElementTree as ET



def counts(tree: ET.ElementTree) -> dict[int, int]:
    """measure index -> the count of the multi-bar rest beginning there (first part)."""
    part = tree.getroot().find("part")
    out = {}
    for index, measure in enumerate(part.findall("measure") if part is not None else []):
        text = (measure.findtext("attributes/measure-style/multiple-rest") or "").strip()
        if text.isdigit() and int(text) > 1:
            out[index] = int(text)
    return out


def printed(ly: Path) -> list[int]:
    """The counts of the multi-bar rests an engraver's source prints, in order."""
    import re
    if not ly.exists():
        return []
    text = ly.read_text(encoding="utf-8", errors="replace")
    return [int(n) for n in re.findall(r"(?<![A-Za-z])R[0-9.]+\*(\d+)(?![/\d])", text) if int(n) > 1]


def shared(a: list[int], b: list[int]) -> int:
    """The length of the longest sequence both lists hold in order."""
    row = [0] * (len(b) + 1)
    for x in a:
        last = 0
        for j, y in enumerate(b, 1):
            last, row[j] = row[j], (last + 1 if x == y else max(row[j], row[j - 1]))
    return row[-1]


def tally(truth_path: Path, read_path: Path) -> Counter:
    truth_tree, read_tree = ET.parse(truth_path), ET.parse(read_path)
    wanted = printed(truth_path.with_suffix(".ly")) or list(counts(truth_tree).values())
    got = list(counts(read_tree).values())
    out: Counter = Counter()
    out["measures in the key"] = len(truth_tree.getroot().find("part").findall("measure"))
    out["measures in the file"] = len(read_tree.getroot().find("part").findall("measure"))
    out["rests printed"] = len(wanted)
    out["bars in them"] = sum(wanted)
    out["rests in the file"] = len(got)
    out["written with the count"] = shared(wanted, got)
    return out


COLUMNS = ("rests printed", "bars in them", "written with the count", "rests in the file",
           "measures in the key", "measures in the file")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("workdir", type=Path)
    ap.add_argument("--tag", default="clean")
    ap.add_argument("--pieces", action="store_true", help="a line for every piece with a rest")
    args = ap.parse_args()
    total: Counter = Counter()
    for piece in sorted(p for p in args.workdir.iterdir() if p.is_dir()):
        truth, read = piece / "truth.musicxml", piece / f"two-{args.tag}.musicxml"
        if not truth.exists() or not read.exists():
            continue
        try:
            one = tally(truth, read)
        except (ET.ParseError, AttributeError):
            continue
        total += one
        if args.pieces and (one["rests printed"] or one["rests in the file"]):
            print(f"{piece.name:22s}" + "".join(f"{one[c]:6d}" for c in COLUMNS))
    for c in COLUMNS:
        print(f"{c:28s}{total[c]:7d}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
