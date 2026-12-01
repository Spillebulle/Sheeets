"""Two runs of `tools/percussion.py` over the same pieces, bar by bar.

    python tools/percussion_compare.py work/dev45-base work/dev45-new --tag clean

A total hides what a change did: 20 notes gained can be 4 bars better, or 30
better and 26 worse.  This scores each run's file against the key exactly as
the tool does (tuplets at their exact lengths, unpitched pieces by place) and
counts, for every bar of the key, the notes each run has right in it: bars
better, the same, worse, and the notes either way.
"""
from __future__ import annotations

import argparse
import sys
import xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from percussion import by_place, is_unpitched  # noqa: E402
from sheeets import notes as notes_mod  # noqa: E402


def right_by_bar(truth_path: Path, read_path: Path) -> dict[tuple[int, int], tuple[int, int]] | None:
    """(staff, key's bar) -> (notes right, notes in the key's bar); None with no file."""
    if not read_path.exists():
        return None
    truth_tree = notes_mod.exact_tuplets(ET.parse(truth_path))
    read_tree = notes_mod.exact_tuplets(ET.parse(read_path))
    truth, read = notes_mod.staves(truth_tree), notes_mod.staves(read_tree)
    if is_unpitched(truth):
        truth, read = by_place(truth), by_place(read)
    comparison = notes_mod.compare(truth, read)
    out: dict[tuple[int, int], tuple[int, int]] = {}
    for s, staff in enumerate(truth):
        for b, bar in enumerate(staff.bars):
            n = sum(1 for e in bar.events if e.pitch != "rest")
            out[(s, b)] = (n, n)
    for d in comparison.differences:
        if d.truth_bar is None or (d.staff, d.truth_bar) not in out:
            continue
        n = out[(d.staff, d.truth_bar)][1]
        lost = sum(1 for e in d.missing if e.pitch != "rest")
        out[(d.staff, d.truth_bar)] = (max(0, n - lost), n)
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("before", type=Path)
    ap.add_argument("after", type=Path)
    ap.add_argument("--tag", default="clean")
    ap.add_argument("--after-tag", default="")
    ap.add_argument("--bars", action="store_true", help="name every bar that changed")
    args = ap.parse_args()
    total = defaultdict(int)
    families: dict[str, dict] = defaultdict(lambda: defaultdict(int))
    print(f"{'piece':<22}{'notes':>7}{'before':>8}{'after':>8}{'better':>8}{'same':>7}{'worse':>7}")
    for holder in sorted(p for p in args.before.iterdir() if (p / "truth.musicxml").exists()):
        truth = holder / "truth.musicxml"
        a = right_by_bar(truth, holder / f"two-{args.tag}.musicxml")
        b = right_by_bar(truth, args.after / holder.name / f"two-{args.after_tag or args.tag}.musicxml")
        if a is None and b is None:
            continue
        keys = (a or b).keys()
        zero = {k: (0, (a or b)[k][1]) for k in keys}
        a, b = a or zero, b or zero
        row = defaultdict(int)
        for k in keys:
            row["notes"] += a[k][1]
            row["before"] += a[k][0]
            row["after"] += b[k][0]
            which = "better" if b[k][0] > a[k][0] else "worse" if b[k][0] < a[k][0] else "same"
            row[which] += 1
            row[which + "_notes"] += abs(b[k][0] - a[k][0])
            if args.bars and which != "same":
                print(f"    {holder.name} staff {k[0] + 1} bar {k[1] + 1}: {a[k][0]} -> {b[k][0]} of {a[k][1]}")
        family = holder.name.rsplit("-", 1)[0]
        for k, v in row.items():
            total[k] += v
            families[family][k] += v
        if row["before"] != row["after"] or row["better"] or row["worse"]:
            print(f"{holder.name:<22}{row['notes']:>7}{row['before']:>8}{row['after']:>8}"
                  f"{row['better']:>8}{row['same']:>7}{row['worse']:>7}")
    print()
    for family in sorted(families):
        r = families[family]
        print(f"{family:<22}{r['notes']:>7}{r['before']:>8}{r['after']:>8}{r['better']:>8}{r['same']:>7}{r['worse']:>7}")
    print(f"{'ALL':<22}{total['notes']:>7}{total['before']:>8}{total['after']:>8}"
          f"{total['better']:>8}{total['same']:>7}{total['worse']:>7}")
    print(f"notes gained in bars better {total['better_notes']}, lost in bars worse {total['worse_notes']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
