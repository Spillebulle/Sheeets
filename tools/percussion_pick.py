"""Choose single-part percussion pieces from PDMX and unpack them.

    python tools/percussion_pick.py --pdmx fleet/datasets/pdmx --per-family 6

Needs `percussion.jsonl` (one line per PDMX score with a percussion part), the
PDMX index `PDMX.csv` and `mxl.tar.gz`.  Only scores with no licence conflict,
a single part and 16-120 bars are considered.  The choice is seeded, so a run
is repeatable.  Writes `<pdmx>/picked/<family>-NN.mxl` and `picked.json`.
"""
from __future__ import annotations

import argparse
import csv
import json
import random
import re
import tarfile
from pathlib import Path

FAMILIES = {
    "snare": "snare|caisse claire|kleine tr",
    "kit": r"drum ?set|drum ?kit|^drums$",
    "bass-drum": "bass drum|gran cassa|grosse caisse",
    "cymbals": "cymb|piatti",
    "triangle": "triang",
    "tambourine": "tamb",
    "timpani": "timp|pauk",
    "glockenspiel": "glock|orchestra bells",
    "xylophone": "xylo",
    "marimba": "marimba",
    "vibraphone": "vibra",
    "tubular-bells": "tubular|chimes",
}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pdmx", type=Path, default=Path("fleet/datasets/pdmx"))
    ap.add_argument("--per-family", type=int, default=6)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--out", type=Path, default=None, help="where to unpack (default <pdmx>/picked)")
    ap.add_argument("--exclude", nargs="*", type=Path, default=[],
                    help="picked.json files of earlier sets: none of their scores is taken again")
    ap.add_argument("--prefix", default="", help="put before each name (u- for an unseen set)")
    # 16-120 bars left 9 single-part pieces in three families once the 144
    # scores of the earlier sets were taken out (2026-12-08); 8-300 left 29.
    ap.add_argument("--min-bars", type=int, default=16)
    ap.add_argument("--max-bars", type=int, default=120)
    args = ap.parse_args()
    used: set[str] = set()
    for f in args.exclude:
        used |= {r["path"] for r in json.loads(f.read_text(encoding="utf-8")).values()}
    if args.exclude:
        print(len(used), "scores of earlier sets left out")

    csv.field_size_limit(10**9)
    with open(args.pdmx / "PDMX.csv", encoding="utf-8", newline="") as handle:
        clean = {r["mxl"].lstrip("./") for r in csv.DictReader(handle)
                 if r["subset:no_license_conflict"] == "True"}
    rows = [json.loads(line) for line in
            open(args.pdmx / "percussion.jsonl", encoding="utf-8")]
    usable = sorted((r for r in rows if r["n_parts"] == 1
                     and args.min_bars <= r["measures"] <= args.max_bars
                     and r["path"].lstrip("./") in clean and r["path"] not in used),
                    key=lambda r: r["path"])

    rng = random.Random(args.seed)
    picked: dict[str, tuple[str, dict]] = {}
    for family, pattern in FAMILIES.items():
        rx = re.compile(pattern, re.I)
        pool = [r for r in usable if rx.search(r["names"][0]) and r["path"] not in picked]
        rng.shuffle(pool)
        print(f"{family:15} {len(pool):4} available, taking {min(len(pool), args.per_family)}")
        for n, r in enumerate(pool[:args.per_family], 1):
            picked[r["path"]] = (f"{args.prefix}{family}-{n:02d}", r)

    out = args.out or args.pdmx / "picked"
    out.mkdir(parents=True, exist_ok=True)
    left = len(picked)
    with tarfile.open(args.pdmx / "mxl.tar.gz", "r|gz") as tar:
        for member in tar:
            if member.name in picked:
                name, _ = picked[member.name]
                (out / f"{name}.mxl").write_bytes(tar.extractfile(member).read())
                left -= 1
                if not left:
                    break
    (out / "picked.json").write_text(
        json.dumps({name: r for name, r in picked.values()}, indent=1), encoding="utf-8")
    print(len(picked) - left, "unpacked,", left, "not found")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
