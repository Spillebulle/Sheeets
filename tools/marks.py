"""The signs round the notes: how many of a key's reached the file, bar by bar.

    python tools/marks.py work/dev45-rr5 [--tag clean] [--pieces]   # a percussion work folder
    python tools/marks.py --key truth.musicxml --file read.musicxml
    python tools/marks.py --between before.musicxml after.musicxml  # two readings of one page

`tools/percussion.py` and `notes.compare` count notes: when, how long, what
pitch.  A hairpin, a fermata, a rehearsal mark, an accent, a double barline
is none of those, so a file can have every note right and none of them, and
nothing printed a figure for it.  This counts them:

    hairpin      a crescendo or diminuendo, in the bar it starts in
    fermata      on a note, a rest or a barline
    rehearsal    a rehearsal mark, by its text
    accent ...   each articulation by its name
    dynamic      each dynamic by its name
    barline      a right barline that is not a plain one, by its style
    repeat       a repeat barline, by its direction
    tuplet       a note under a tuplet, by the tuplet's number
    head         a notehead that is not an ordinary one, by its shape
    grace        a grace note
    tie          a tie that starts
    roll         a tremolo mark
    time         a time signature stated

Bars are lined up as `notes.compare` lines them up (by their notes), so a
dropped bar does not push every later sign into the wrong bar.  For each
sort: in the key, in the file, and **in the same bar of both** (the smaller
count of each exact label, summed over paired bars).  That last figure is
what "right" means here; it does not look at where in the bar a sign is.

What it cannot see: where a hairpin ends, which note an accent is on, and
anything the key does not have -- engraved keys carry hairpins, fermatas and
articulations but few rehearsal marks, and LilyPond prints some signs the
key's MusicXML never held.  With `--between` the two files are two readings
and the figure is agreement, not accuracy.
"""
from __future__ import annotations

import argparse
import sys
from collections import Counter
from pathlib import Path
from xml.etree import ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from sheeets import notes as notes_mod  # noqa: E402

ARTICULATIONS = ("accent", "strong-accent", "staccato", "tenuto", "staccatissimo",
                 "detached-legato", "spiccato", "stress", "unstress")


def labels(measure: ET.Element) -> Counter:
    """Every counted sign of one measure, as `sort:what`."""
    out: Counter = Counter()
    for wedge in measure.iter("wedge"):
        if wedge.get("type") in ("crescendo", "diminuendo"):
            out[f"hairpin:{wedge.get('type')}"] += 1
    out["fermata:"] += sum(1 for _ in measure.iter("fermata"))
    for mark in measure.iter("rehearsal"):
        out[f"rehearsal:{(mark.text or '').strip()}"] += 1
    for found in measure.iter("articulations"):
        for child in found:
            if child.tag in ARTICULATIONS:
                out[f"{child.tag}:"] += 1
    for found in measure.iter("dynamics"):
        for child in found:
            out[f"dynamic:{child.tag}"] += 1
    for barline in measure.findall("barline"):
        style = (barline.findtext("bar-style") or "").strip()
        if style and style != "regular" and barline.get("location", "right") == "right":
            out[f"barline:{style}"] += 1
        repeat = barline.find("repeat")
        if repeat is not None:
            out[f"repeat:{repeat.get('direction')}"] += 1
    for time in measure.iter("time"):
        out[f"time:{time.findtext('beats')}/{time.findtext('beat-type')}"] += 1
    for note in measure.findall("note"):
        if note.find("grace") is not None:
            out["grace:"] += 1
        number = note.findtext("time-modification/actual-notes")
        if number and note.find("rest") is None:
            out[f"tuplet:{number.strip()}"] += 1
        head = (note.findtext("notehead") or "").strip()
        if head and head != "normal":
            out[f"head:{head}"] += 1
        if any(tie.get("type") == "start" for tie in note.findall("tie")):
            out["tie:"] += 1
        if note.find("notations/ornaments/tremolo") is not None:
            out["roll:"] += 1
    return +out


def sort_of(label: str) -> str:
    return label.split(":", 1)[0]


def tally(key: ET.ElementTree, read: ET.ElementTree) -> dict[str, list[int]]:
    """sort -> [in the key, in the file, in the same bar of both]."""
    out: dict[str, list[int]] = {}
    key_parts, read_parts = key.getroot().findall("part"), read.getroot().findall("part")
    key_staves, read_staves = notes_mod.staves(key), notes_mod.staves(read)
    pairs = notes_mod.compare(key_staves, read_staves).pairs
    for at in range(max(len(key_parts), len(read_parts))):
        mine = [labels(m) for m in key_parts[at].findall("measure")] if at < len(key_parts) else []
        theirs = [labels(m) for m in read_parts[at].findall("measure")] \
            if at < len(read_parts) else []
        for found, column in ((mine, 0), (theirs, 1)):
            for counted in found:
                for label, n in counted.items():
                    out.setdefault(sort_of(label), [0, 0, 0])[column] += n
        # the bars of this part's first staff, as the notes pair them
        k_staff = next((s for s in key_staves if at < len(key_parts)
                        and s.part == key_parts[at].get("id")), None)
        r_staff = next((s for s in read_staves if at < len(read_parts)
                        and s.part == read_parts[at].get("id")), None)
        if k_staff is None or r_staff is None:
            continue
        for i, j in pairs:
            if i is None or j is None or i >= len(k_staff.bars) or j >= len(r_staff.bars):
                continue
            a, b = k_staff.bars[i], r_staff.bars[j]
            # a rest of several bars is one bar here and several measures there
            have: Counter = Counter()
            for index in range(a.source, min(a.source + max(a.span, 1), len(mine))):
                have.update(mine[index])
            got: Counter = Counter()
            for index in range(b.source, min(b.source + max(b.span, 1), len(theirs))):
                got.update(theirs[index])
            for label, n in (have & got).items():
                out.setdefault(sort_of(label), [0, 0, 0])[2] += n
    return out


def show(title: str, counted: dict[str, list[int]], names=("key", "file", "same bar")) -> None:
    print(title)
    print(f"  {'':14s} {names[0]:>8s} {names[1]:>8s} {names[2]:>9s}")
    for sort in sorted(counted):
        a, b, c = counted[sort]
        print(f"  {sort:14s} {a:8d} {b:8d} {c:9d}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("workdir", type=Path, nargs="?")
    ap.add_argument("--tag", default="clean")
    ap.add_argument("--pieces", action="store_true", help="a table for every piece")
    ap.add_argument("--key", type=Path)
    ap.add_argument("--file", type=Path)
    ap.add_argument("--between", type=Path, nargs=2, metavar=("BEFORE", "AFTER"))
    args = ap.parse_args()
    if args.between:
        show(f"{args.between[0].name} -> {args.between[1].name} (agreement, not accuracy)",
             tally(ET.parse(args.between[0]), ET.parse(args.between[1])),
             ("before", "after", "same bar"))
        return 0
    if args.key and args.file:
        show(f"{args.file.name} against {args.key.name}",
             tally(ET.parse(args.key), ET.parse(args.file)))
        return 0
    if not args.workdir:
        ap.error("a work folder, or --key and --file, or --between")
    total: dict[str, list[int]] = {}
    pieces = 0
    for piece in sorted(p for p in args.workdir.iterdir() if p.is_dir()):
        truth, read = piece / "truth.musicxml", piece / f"two-{args.tag}.musicxml"
        if not truth.exists() or not read.exists():
            continue
        try:
            counted = tally(ET.parse(truth), ET.parse(read))
        except ET.ParseError as exc:
            print(f"{piece.name}: {exc}", file=sys.stderr)
            continue
        pieces += 1
        if args.pieces:
            show(piece.name, counted)
        for sort, row in counted.items():
            held = total.setdefault(sort, [0, 0, 0])
            for k in range(3):
                held[k] += row[k]
    show(f"{args.workdir} ({args.tag}): {pieces} piece(s)", total)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
