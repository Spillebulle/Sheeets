"""Percussion parts out of PDMX: a held-out set nobody has read, and pieces to learn from.

    python tools/percussion_parts.py unpack                       # every score with a percussion part, once
    python tools/percussion_parts.py heldout --seed 20261130 --out work/percussion-heldout4
    python tools/percussion_parts.py train --out work/train/pieces --heldout work/percussion-heldout4

`tools/percussion_pick.py` takes whole one-part pieces, and by 2026-11-14 that
pool was nearly used up: three held-out sets had been spent on it and only
snare, kit and marimba had anything left.  A PDMX score of several parts with
a percussion part in it is the other source (6,313 of them with no licence
conflict): this lifts that one part out as a piece of its own.

Two uses that must never share a piece.  `heldout` picks by seed, before
anything is read, and writes what it picked and what it turned away.  `train`
takes everything else, and leaves out any piece that is in a tuning or
held-out set -- or that *is* one of them under another PDMX id, which is
judged by the bars two pieces have in common (`same_music`).
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import random
import re
import sys
import tarfile
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from percussion_pick import FAMILIES  # noqa: E402

PDMX = Path("fleet/datasets/pdmx")
UNPACKED = Path("work/pdmx-perc")
EARLIER = [PDMX / "picked", Path("work/percussion-heldout/picked"), Path("work/percussion-heldout2/picked"),
           Path("work/percussion-heldout3/picked")]


def unpack() -> None:
    rows = [json.loads(line) for line in open(PDMX / "percussion.jsonl", encoding="utf-8")]
    want = {r["path"].lstrip("./") for r in rows}
    UNPACKED.mkdir(parents=True, exist_ok=True)
    done = 0
    with tarfile.open(PDMX / "mxl.tar.gz", "r|gz") as tar:
        for member in tar:
            name = member.name.lstrip("./")
            if name in want:
                (UNPACKED / Path(name).name).write_bytes(tar.extractfile(member).read())
                done += 1
                if done == len(want):
                    break
    print(done, "of", len(want), "unpacked")


def score_xml(mxl: Path) -> ET.Element:
    with zipfile.ZipFile(mxl) as z:
        inner = [n for n in z.namelist() if n.endswith("xml") and "META-INF" not in n]
        return ET.fromstring(z.read(inner[0]))


def family_of(name: str) -> str | None:
    for family, pattern in FAMILIES.items():
        if re.search(pattern, name or "", re.I):
            return family
    return None


def one_part(root: ET.Element, family: str | None) -> ET.Element | None:
    """The score with only its first part of `family` (None: its only part).
    The other parts and their entries in the part list are taken out.  Of the
    part that stays only the score's breaks, staff size and page are dropped."""
    plist = root.find("part-list")
    if plist is None:
        return None
    names = {sp.get("id"): (sp.findtext("part-name") or "") for sp in plist.iter("score-part")}
    keep = None
    for part in root.findall("part"):
        if family is None or family_of(names.get(part.get("id"), "")) == family:
            keep = part.get("id")
            break
    if keep is None:
        return None
    for part in root.findall("part"):
        if part.get("id") != keep:
            root.remove(part)
    for child in list(plist):
        if child.tag != "score-part" or child.get("id") != keep:
            plist.remove(child)
    if family is not None:
        # The score's line and page breaks were made for all its staves: kept,
        # they put a bar or two of the part on each page (one lifted part of
        # 83 bars came out on 83 pages).  The part is laid out afresh.
        for mark in root.iter("print"):
            mark.attrib.pop("new-page", None)
            mark.attrib.pop("new-system", None)
        # ... and at an ordinary part's size on an ordinary page: a full score's
        # staff is a part's halved (one lifted bass drum came out with 11 px
        # between its lines at 300 dpi, on a landscape page).
        for old in root.findall("defaults"):
            root.remove(old)
    return root


def bars(root: ET.Element) -> list[tuple]:
    """Each bar of the (one) part as what is written in it, for telling two files of one piece."""
    out = []
    for measure in root.iter("measure"):
        bar = []
        for note in measure.findall("note"):
            if note.find("grace") is not None:
                continue
            place = "r" if note.find("rest") is not None else (
                (note.findtext("pitch/step") or note.findtext("unpitched/display-step") or "?")
                + (note.findtext("pitch/octave") or note.findtext("unpitched/display-octave") or ""))
            bar.append((note.findtext("type") or "", len(note.findall("dot")), place,
                        note.find("chord") is not None))
        out.append(tuple(bar))
    return out


def marks(root: ET.Element) -> set:
    """The bars with something to tell them by: four notes or more."""
    return {b for b in bars(root) if sum(1 for n in b if n[2] != "r") >= 4}


def same_music(a: set, b: set) -> float:
    """How much of the smaller piece's telling bars the other also has."""
    least = min(len(a), len(b))
    return len(a & b) / least if least >= 5 else 0.0


def count_notes(root: ET.Element) -> int:
    return sum(1 for n in root.iter("note") if n.find("rest") is None)


def write_mxl(root: ET.Element, target: Path) -> None:
    data = io.BytesIO()
    ET.ElementTree(root).write(data, encoding="utf-8", xml_declaration=True)
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("score.xml", data.getvalue())


def index() -> tuple[list[dict], set[str]]:
    csv.field_size_limit(10 ** 9)
    with open(PDMX / "PDMX.csv", encoding="utf-8", newline="") as handle:
        clean = {r["mxl"].lstrip("./") for r in csv.DictReader(handle)
                 if r["subset:no_license_conflict"] == "True"}
    rows = [json.loads(line) for line in open(PDMX / "percussion.jsonl", encoding="utf-8")]
    rows = sorted((r for r in rows if r["path"].lstrip("./") in clean), key=lambda r: r["path"])
    used = set()
    for folder in EARLIER:
        used |= {r["path"] for r in json.loads((folder / "picked.json").read_text(encoding="utf-8")).values()}
    return rows, used


def earlier_marks(more: list[Path] = ()) -> dict[str, set]:
    out = {}
    for folder in [*EARLIER, *more]:
        for mxl in sorted(Path(folder).glob("*.mxl")):
            try:
                out[mxl.stem] = marks(score_xml(mxl))
            except Exception:
                pass
    return out


def candidates(rows: list[dict], used: set[str]) -> dict[str, list[tuple[dict, str | None]]]:
    """family -> [(row, family to lift out or None for a one-part piece)], unused scores only."""
    pools: dict[str, list] = {}
    for r in rows:
        if r["path"] in used:
            continue
        if r["n_parts"] == 1:
            family = family_of(r["names"][0])
            if family:
                pools.setdefault(family, []).append((r, None))
        else:
            for family in dict.fromkeys(f for f in map(family_of, r["hits"]) if f):
                pools.setdefault("+" + family, []).append((r, family))
    return pools


def lifted(row: dict, family: str | None) -> ET.Element | None:
    try:
        return one_part(score_xml(UNPACKED / Path(row["path"]).name), family)
    except Exception:
        return None


# What the fourth held-out set is: whole one-part pieces where any are left,
# parts lifted out of larger scores for the families that have none.
QUOTA = {"snare": 8, "kit": 8, "marimba": 5, "+timpani": 3, "+glockenspiel": 2, "+xylophone": 2,
         "+vibraphone": 2, "+bass-drum": 2, "+cymbals": 1, "+tambourine": 1, "+triangle": 1, "+snare": 2,
         "+kit": 2}


def heldout(out: Path, seed: int, prefix: str) -> None:
    rows, used = index()
    known = earlier_marks()
    pools = candidates(rows, used)
    rng = random.Random(seed)
    picked, turned = {}, []
    target = out / "picked"
    target.mkdir(parents=True, exist_ok=True)
    taken_paths: set[str] = set()
    for family, quota in QUOTA.items():
        pool = [c for c in pools.get(family, []) if 16 <= c[0]["measures"] <= 120
                and c[0]["path"] not in taken_paths]
        rng.shuffle(pool)
        got = 0
        for row, lift in pool:
            if got == quota:
                break
            root = lifted(row, lift)
            if root is None:
                turned.append((row["path"], "could not be opened"))
                continue
            if count_notes(root) < 30:
                turned.append((row["path"], "fewer than 30 notes in the part"))
                continue
            mine = marks(root)
            twin = max(((same_music(mine, m), name) for name, m in known.items()), default=(0.0, ""))
            if twin[0] >= 0.8:
                turned.append((row["path"], f"the same music as {twin[1]} ({twin[0]:.2f} of its bars)"))
                continue
            got += 1
            name = f"{prefix}-{family.lstrip('+')}{'p' if lift else ''}-{got:02d}"
            write_mxl(root, target / f"{name}.mxl")
            picked[name] = {**row, "lifted": lift, "part_notes": count_notes(root)}
            known[name] = mine
            taken_paths.add(row["path"])
        print(f"{family:15} {len(pool):4} to choose from, took {got}")
    (target / "picked.json").write_text(json.dumps(picked, indent=1), encoding="utf-8")
    (target / "turned-away.json").write_text(json.dumps(turned, indent=1), encoding="utf-8")
    print(len(picked), "picked,", len(turned), "turned away")


def train(out: Path, held: list[Path], seed: int, per_family: int, most_bars: int,
          skip: list[Path] = (), prefix: str = "") -> None:
    """`skip`: manifests of earlier batches, whose scores are not taken again."""
    rows, used = index()
    for manifest_path in skip:
        used |= {r["path"] for r in json.loads(Path(manifest_path).read_text("utf-8")).values()}
    for folder in held:
        used |= {r["path"] for r in json.loads((folder / "picked" / "picked.json").read_text("utf-8")).values()}
    known = earlier_marks([f / "picked" for f in held])
    pools = candidates(rows, used)
    rng = random.Random(seed)
    out.mkdir(parents=True, exist_ok=True)
    manifest, twins, seen = {}, 0, []
    for family in sorted(pools):
        pool = [c for c in pools[family] if 8 <= c[0]["measures"] <= most_bars]
        rng.shuffle(pool)
        got = 0
        for row, lift in pool:
            if got == per_family:
                break
            root = lifted(row, lift)
            if root is None or count_notes(root) < 30:
                continue
            mine = marks(root)
            if any(same_music(mine, m) >= 0.3 for m in known.values()):
                twins += 1
                continue
            if any(same_music(mine, m) >= 0.8 for m in seen):
                continue                                  # the same piece twice teaches nothing new
            seen.append(mine)
            got += 1
            name = f"{prefix}{family.lstrip('+')}{'p' if lift else ''}-{got:04d}"
            ET.ElementTree(root).write(out / f"{name}.musicxml", encoding="utf-8", xml_declaration=True)
            manifest[name] = {"path": row["path"], "lifted": lift, "notes": count_notes(root)}
        print(f"{family:15} {len(pool):5} to choose from, took {got}", flush=True)
    (out / "manifest.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    print(len(manifest), "pieces;", twins, "left out as the same music as a tuning or held-out piece")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("what", choices=["unpack", "heldout", "train"])
    ap.add_argument("--out", type=Path)
    ap.add_argument("--seed", type=int, default=20261130)
    ap.add_argument("--prefix", default="u")
    ap.add_argument("--heldout", type=Path, action="append", default=[])
    ap.add_argument("--per-family", type=int, default=60)
    ap.add_argument("--most-bars", type=int, default=160)
    ap.add_argument("--skip", type=Path, action="append", default=[],
                    help="train: a manifest.json of an earlier batch, not to be taken from again")
    args = ap.parse_args()
    if args.what == "unpack":
        unpack()
    elif args.what == "heldout":
        heldout(args.out, args.seed, args.prefix)
    else:
        train(args.out, args.heldout, args.seed, args.per_family, args.most_bars, args.skip,
              "" if args.prefix == "u" else args.prefix)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
