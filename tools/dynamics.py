"""Each dynamic of a key held against a file's: right bar, right beat, right mark.

    python tools/dynamics.py work/dev45-rr5 [--tag clean] [--pieces] [--list]
    python tools/dynamics.py --key truth.musicxml --file read.musicxml [--list]
    python tools/dynamics.py --between before.musicxml after.musicxml [--list]

`tools/marks.py` counts a dynamic right when its bar has one of the same name.
That cannot see the fault a player meets first: an `mf` printed under the last
note of a bar and written after it, which any program draws at the head of the
next bar.  Here a dynamic is placed at a *beat*: the note or rest of its part
it stands at, which is the first one to start at or after the place the file
gives it (`<offset>` counted), or the end of the bar.

Bars are lined up by their notes (`notes.compare`), as in `marks.py`.  Each
dynamic of the key is then, in this order and each used once:

    right        the same mark at the same beat of the same bar
    beat         the same mark in the same bar, at another beat
    mark         another mark at the same beat of the same bar
    bar          the same mark in the bar before or after
    missing      none of those

and a dynamic of the file that none of them used is `invented`.  With
`--between` the two files are two readings of one page, and the figures are
agreement.
"""
from __future__ import annotations

import argparse
import sys
from collections import Counter
from fractions import Fraction
from pathlib import Path
from xml.etree import ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from sheeets import notes as notes_mod  # noqa: E402

SORTS = ("right", "beat", "mark", "bar", "missing", "invented")


def _number(node: ET.Element, path: str) -> Fraction:
    try:
        return Fraction((node.findtext(path) or "0").strip() or "0")
    except ValueError:
        return Fraction(0)


def dynamics(part: ET.Element) -> list[list[tuple[Fraction, str]]]:
    """For each measure of a part, its dynamics as (beat in quarters, name),
    the beat being the start of the note or rest each stands at."""
    out, divisions = [], Fraction(1)
    for measure in part.findall("measure"):
        at = end = Fraction(0)
        found: list[tuple[Fraction, str]] = []
        starts: set[Fraction] = set()
        for child in measure:
            if child.tag == "attributes" and child.find("divisions") is not None:
                divisions = _number(child, "divisions") or divisions
            elif child.tag == "backup":
                at -= _number(child, "duration") / divisions
            elif child.tag == "forward":
                at += _number(child, "duration") / divisions
            elif child.tag == "note":
                found += [(at, mark.tag) for held in child.findall("notations/dynamics")
                          for mark in held]
                if child.find("chord") is None and child.find("grace") is None:
                    starts.add(at)
                    at += _number(child, "duration") / divisions
            elif child.tag == "direction":
                place = at + _number(child, "offset") / divisions
                for held in child.iter("dynamics"):
                    for mark in held:
                        name = mark.tag if mark.tag != "other-dynamics" else (mark.text or "?")
                        found.append((place, name))
            end = max(end, at)
        out.append([(min([s for s in starts if s >= place], default=end), name)
                    for place, name in found])
    return out


def judge(key: list[list[tuple[Fraction, str]]], read: list[list[tuple[Fraction, str]]]
          ) -> list[tuple[str, int, str]]:
    """(sort, bar, what) for each dynamic of two lists of paired bars."""
    out = []
    left = [list(bar) for bar in read]
    over = [list(bar) for bar in key]

    def take(sort, fits, steps=(0,)):
        for at, bar in enumerate(over):
            for mark in list(bar):
                for step in steps:
                    if not 0 <= at + step < len(left):
                        continue
                    other = next((o for o in left[at + step] if fits(mark, o)), None)
                    if other is None:
                        continue
                    left[at + step].remove(other)
                    bar.remove(mark)
                    what = f"{mark[1]} at {float(mark[0]):g}"
                    if sort != "right":
                        what += f", read {other[1]} at {float(other[0]):g}"
                        if step:
                            what += f" of bar {at + step + 1}"
                    out.append((sort, at, what))
                    break

    take("right", lambda a, b: a == b)
    take("beat", lambda a, b: a[1] == b[1])
    take("mark", lambda a, b: a[0] == b[0])
    take("bar", lambda a, b: a[1] == b[1], (1, -1))
    out += [("missing", at, f"{m[1]} at {float(m[0]):g}") for at, bar in enumerate(over)
            for m in bar]
    out += [("invented", at, f"{m[1]} at {float(m[0]):g}") for at, bar in enumerate(left)
            for m in bar]
    return out


def held_against(key: ET.ElementTree, read: ET.ElementTree, signs=None) -> list[tuple[str, str]]:
    """(sort, where and what) for every dynamic of the two files, or for
    whatever else `signs` finds in a part (`tools/signs.py`)."""
    signs = signs or dynamics
    out = []
    key_parts, read_parts = key.getroot().findall("part"), read.getroot().findall("part")
    key_staves, read_staves = notes_mod.staves(key), notes_mod.staves(read)
    pairs = notes_mod.compare(key_staves, read_staves).pairs

    def of(staff, every, index):
        if staff is None or index is None or index >= len(staff.bars):
            return []
        bar = staff.bars[index]     # a rest of several bars is one bar here
        return [mark for k in range(bar.source, min(bar.source + max(bar.span, 1), len(every)))
                for mark in every[k]]

    for at in range(max(len(key_parts), len(read_parts))):
        mine = signs(key_parts[at]) if at < len(key_parts) else []
        theirs = signs(read_parts[at]) if at < len(read_parts) else []
        k_staff = next((s for s in key_staves if mine and s.part == key_parts[at].get("id")), None)
        r_staff = next((s for s in read_staves
                        if theirs and s.part == read_parts[at].get("id")), None)
        if k_staff is None or r_staff is None:
            rows = [(bar, []) for bar in mine] + [([], bar) for bar in theirs]
        else:
            rows = [(of(k_staff, mine, i), of(r_staff, theirs, j)) for i, j in pairs]
        for sort, row, what in judge([a for a, _b in rows], [b for _a, b in rows]):
            out.append((sort, f"part {at + 1} bar {row + 1}: {what}"))
    return out


def line(title: str, counted: Counter) -> str:
    key = sum(n for sort, n in counted.items() if sort != "invented")
    return f"{title:34s} key {key:5d}  " + "  ".join(f"{s} {counted[s]:4d}" for s in SORTS)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("workdir", type=Path, nargs="?")
    ap.add_argument("--tag", default="clean")
    ap.add_argument("--pieces", action="store_true", help="a line for every piece")
    ap.add_argument("--list", action="store_true", help="every dynamic that is not right")
    ap.add_argument("--key", type=Path)
    ap.add_argument("--file", type=Path)
    ap.add_argument("--between", type=Path, nargs=2, metavar=("BEFORE", "AFTER"))
    args = ap.parse_args()
    if args.between:
        work = [("agreement, not accuracy", *args.between)]
    elif args.key and args.file:
        work = [(args.file.name, args.key, args.file)]
    elif args.workdir:
        work = [(p.name, p / "truth.musicxml", p / f"two-{args.tag}.musicxml")
                for p in sorted(args.workdir.iterdir()) if (p / "truth.musicxml").exists()
                and (p / f"two-{args.tag}.musicxml").exists()]
    else:
        ap.error("a work folder, or --key and --file, or --between")
    total: Counter = Counter()
    for name, key, read in work:
        found = held_against(ET.parse(key), ET.parse(read))
        counted = Counter(sort for sort, _what in found)
        total.update(counted)
        if args.pieces and counted:
            print(line(name, counted))
        if args.list:
            for sort, what in found:
                if sort != "right":
                    print(f"  {name}: {sort}: {what}")
    print(line(f"{len(work)} file(s)" + (f", {args.tag}" if args.workdir else ""), total))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
