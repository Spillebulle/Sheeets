"""How many of a key's rolls reached the file, over a percussion work folder.

    python tools/rolls.py work/dev45-base [--tag clean] [--pieces]

`tools/percussion.py` counts notes.  A roll -- the strokes drawn across a
note's stem, `<tremolo type="single">` in MusicXML -- is not part of a note's
time, place or length, so a file can have every note right and no roll in it.
This reads each piece's `truth.musicxml` and `two-<tag>.musicxml` and counts:

- the rolled notes the key has at all;
- of those, the ones on a note the file has right (`notes.roll_tally` can
  only pair a roll with a note that is there);
- of those, the ones the file marks, and the ones it marks with the same
  number of strokes;
- notes the file marks and the key does not.
"""
from __future__ import annotations

import argparse
import sys
from collections import Counter
from pathlib import Path
from xml.etree import ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from sheeets import notes as notes_mod  # noqa: E402


def tally(truth_path: Path, read_path: Path) -> Counter:
    truth = notes_mod.staves(notes_mod.exact_tuplets(ET.parse(truth_path)))
    read = notes_mod.staves(notes_mod.exact_tuplets(ET.parse(read_path)))
    out: Counter = Counter()
    out["in the key"] = sum(1 for s in truth for b in s.bars for e in b.notes if e.roll)
    out["in the file"] = sum(1 for s in read for b in s.bars for e in b.notes if e.roll)
    for (want, got), n in notes_mod.roll_tally(truth, read).items():
        if want:
            out["on a note read right"] += n
            if got:
                out["marked"] += n
            if got == want:
                out["marked with the same strokes"] += n
        elif got:
            out["marked where the key has none"] += n
    return out


COLUMNS = ("in the key", "on a note read right", "marked", "marked with the same strokes",
           "marked where the key has none", "in the file")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("workdir", type=Path)
    ap.add_argument("--tag", default="clean")
    ap.add_argument("--pieces", action="store_true", help="a line for every piece with a roll")
    args = ap.parse_args()
    total: Counter = Counter()
    for piece in sorted(p for p in args.workdir.iterdir() if p.is_dir()):
        truth, read = piece / "truth.musicxml", piece / f"two-{args.tag}.musicxml"
        if not truth.exists() or not read.exists():
            continue
        try:
            one = tally(truth, read)
        except ET.ParseError:
            continue
        total += one
        if args.pieces and (one["in the key"] or one["in the file"]):
            print(f"{piece.name:24s}" + "".join(f"{one[c]:7d}" for c in COLUMNS))
    for c in COLUMNS:
        print(f"{c:32s}{total[c]:7d}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
