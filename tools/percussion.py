"""Percussion music people actually wrote, engraved here and read back.

    python tools/percussion.py --degrade photocopy --tag photocopy
    python tools/percussion.py --only snare,timpani-01

`tools/roundtrip.py` invents its music and none of it is percussion.  This
takes single-part pieces out of PDMX (`tools/percussion_pick.py` chooses and
unpacks them), engraves each with LilyPond, puts the page through `transcribe`
and scores what comes back against the file it was engraved from.

A figure from here is a ceiling for the same reason a roundtrip figure is: one
engraver, simulated damage.  What is different is the music.

Unpitched notes need a second score.  The engine reads where a notehead sits on
the staff, not which drum it is, and it mostly writes that as an ordinary pitch
under a treble clef.  So `exact` holds a note to what the file says, and for an
unpitched piece `place` asks only whether the right rhythm landed on the right
line or space, however it was encoded.  `place` is the musical question; `exact`
says what somebody opening the file in an editor would find.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
import xml.etree.ElementTree as ET
import zipfile
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import roundtrip  # noqa: E402

from sheeets import notes as notes_mod  # noqa: E402
from sheeets.engrave import _plain_staff  # noqa: E402


def unpack(mxl: Path, target: Path) -> None:
    with zipfile.ZipFile(mxl) as z:
        inner = [n for n in z.namelist() if n.endswith("xml") and "META-INF" not in n]
        target.write_bytes(z.read(inner[0]))


def is_unpitched(staves: list[notes_mod.Staff]) -> bool:
    return any(e.pitch.startswith("x:") for s in staves for b in s.bars for e in b.events)


def by_place(staves: list[notes_mod.Staff]) -> list[notes_mod.Staff]:
    """The same staves with every note reduced to its place on the staff."""
    def place(pitch: str) -> str:
        if pitch == "rest":
            return pitch
        return re.sub(r"[#b]+|^x:", "", pitch)

    for staff in staves:
        for bar in staff.bars:
            bar.events = [replace(e, pitch=place(e.pitch)) for e in bar.events]
    return staves


def noteheads(tree: ET.ElementTree) -> int:
    return sum(1 for n in tree.iter("notehead") if (n.text or "") in ("x", "cross", "diamond"))


class Nobody:
    """A second engine that reads nothing, for `--alone`: the first engine and
    the rules that need only its own detections, without Audiveris's hours."""
    name = "nobody"

    def available(self) -> bool:
        return True

    def recognize_page(self, image: Path, out_dir: Path, timeout: int = 0) -> Path:
        raise RuntimeError("no second engine was asked")


def verovio_pages(musicxml: Path, folder: Path, font: str, reuse: bool) -> Path:
    """The piece set by Verovio (`tools/verovio_pages.py`), as a folder of
    pages.  Verovio lives in another environment, named by `SHEEETS_LAB_PYTHON`."""
    import os
    import subprocess
    if reuse and any(folder.glob("page*.png")):
        return folder
    python = os.environ.get("SHEEETS_LAB_PYTHON", "C:/Users/spill/.venvs/sheeets-lab/Scripts/python.exe")
    run = subprocess.run([python, str(Path(__file__).with_name("verovio_pages.py")), str(musicxml), str(folder),
                          "--font", font], capture_output=True, text=True, encoding="utf-8", errors="replace",
                         timeout=600)
    if not any(folder.glob("page*.png")):
        raise RuntimeError("verovio: " + (run.stderr.strip().splitlines() or ["no pages"])[-1])
    return folder


def degrade_images(pages: Path, folder: Path, how: str, seed: int = 0) -> Path:
    """`roundtrip.degrade` for pages that are already pictures: the same turn,
    blur, grain and squeezed greys, at the size they have."""
    import numpy as np
    from PIL import Image, ImageFilter
    _dpi, angle, blur, sigma, black, white = roundtrip.DEGRADE[how]
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob("*.png"):
        old.unlink()
    rng = np.random.default_rng(seed)
    for path in sorted(pages.glob("page*.png")):
        image = Image.open(path).convert("L")
        image = image.rotate(angle, resample=Image.BICUBIC, fillcolor=255, expand=False)
        image = image.filter(ImageFilter.GaussianBlur(blur))
        array = black + np.asarray(image, dtype=np.float32) * (white - black) / 255.0
        array += rng.normal(0.0, sigma, array.shape)
        Image.fromarray(np.clip(array, 0, 255).astype("uint8")).save(folder / path.name, dpi=(300, 300))
    return folder


def run_piece(mxl: Path, workdir: Path, how: str | None, reuse: bool, options: dict) -> dict:
    from sheeets.transcribe import transcribe

    name = mxl.stem
    row: dict = {"name": name, "family": name.rsplit("-", 1)[0], "input": how or "clean"}
    holder = workdir / name
    holder.mkdir(parents=True, exist_ok=True)
    truth_path = holder / "truth.musicxml"
    unpack(mxl, truth_path)
    pdf = holder / "truth.pdf"
    engraver = options.get("engraver") or "lilypond"
    try:
        if engraver == "verovio":
            source = verovio_pages(truth_path, holder / "pages-verovio", options.get("font") or "Leipzig", reuse)
            if how:
                source = degrade_images(source, holder / f"pages-verovio-{how}", how)
            row["input"] = "verovio-" + row["input"]
        else:
            if not (reuse and pdf.exists()):
                roundtrip.engrave(truth_path, pdf, 20, rewrite=_plain_staff)
            source = roundtrip.degrade(pdf, holder / f"pages-{how}", how) if how else pdf
    except Exception as exc:
        row["error"] = "engrave: " + str(exc).strip().splitlines()[-1][:160]
        return row
    tag = row["input"]
    started = time.time()
    try:
        if options.get("two"):
            from sheeets.two_engines import read_with_two_engines
            more = {"second": Nobody()} if options.get("alone") else {}
            result = read_with_two_engines(source, holder / f"two-{tag}.musicxml",
                                           workdir=holder / f"two-{tag}", reuse=reuse,
                                           preview=False, readings=options.get("readings", 3), **more)
        else:
            result = transcribe(source, holder / f"read-{tag}.musicxml", workdir=holder / f"work-{tag}",
                                reuse=reuse, preview=False,
                                **{k: v for k, v in options.items() if k not in ("engraver", "font", "alone")})
    except Exception as exc:  # a piece that cannot be read is a result too
        row["error"] = str(exc).strip().splitlines()[-1][:160]
        return row
    # Scored with tuplets at their exact lengths: a key exported at 480 to the
    # quarter rounds a septuplet, and a reading that writes it exactly could
    # never be counted right (`notes.exact_tuplets`).
    truth_tree = notes_mod.exact_tuplets(ET.parse(truth_path))
    read_tree = notes_mod.exact_tuplets(ET.parse(result.musicxml))
    truth, read = notes_mod.staves(truth_tree), notes_mod.staves(read_tree)
    unpitched = is_unpitched(truth)
    exact = notes_mod.compare(truth, read)
    t = exact.total
    clefs = Counter(b.clef for s in read for b in s.bars[:1])
    row.update({
        "seconds": round(time.time() - started, 1),
        "unpitched": unpitched,
        "staves": [exact.staves_truth, exact.staves_read],
        "notes": t.truth, "read": t.read, "exact": t.exact, "f1": round(t.f1, 4),
        "bars": t.bars, "bars_exact": t.bars_exact,
        "bars_missing": t.bars_missing, "bars_extra": t.bars_extra,
        "doubts": len(result.doubts),
        "clef_read": ",".join(sorted(str(c) for c in clefs)),
        "read_as_unpitched": sum(1 for _ in read_tree.iter("unpitched")),
        "heads_truth": noteheads(truth_tree), "heads_read": noteheads(read_tree),
    })
    final, scored = exact, (truth, read)
    if unpitched:
        scored = (by_place(notes_mod.staves(truth_tree)), by_place(notes_mod.staves(read_tree)))
        final = notes_mod.compare(*scored)
    # The noteheads of the notes counted right, as (key's shape, file's shape):
    # reported, never part of `place` or `exact` (`notes.head_tally`).
    row["heads"] = {f"{a}>{b}": n for (a, b), n in
                    sorted(notes_mod.head_tally(*scored, final).items())}
    p = final.total
    row.update({"place": p.exact, "place_read": p.read, "place_f1": round(p.f1, 4),
                "place_bars_exact": p.bars_exact})
    # How good is the list of bars to check: of the wrong bars, how many it
    # points at, and how many of the bars it points at are wrong.
    wrong = {(d.staff, d.read_bar) for d in final.differences if d.read_bar is not None}
    flagged = result.flagged_bars() or set()
    row.update({"wrong_bars": len(wrong), "flagged_bars": len(flagged),
                "wrong_and_flagged": len(wrong & flagged)})
    (holder / f"differences-{tag}.txt").write_text(
        "\n".join(d.describe() for d in final.differences), encoding="utf-8")
    return row


def show(rows: list[dict]) -> None:
    print(f"{'piece':<20}{'input':<11}{'notes':>6}{'read':>6}{'exact F1':>9}{'place F1':>9}"
          f"{'bars':>9}{'staves':>7}  {'clef read':<11}{'heads':>10}{'doubts':>7}{'sec':>6}")
    for r in rows:
        if "error" in r:
            print(f"{r['name']:<20}{r['input']:<11}  FAILED: {r['error']}")
            continue
        print(f"{r['name']:<20}{r['input']:<11}{r['notes']:>6}{r['read']:>6}{r['f1']:>9.3f}"
              f"{r['place_f1']:>9.3f}{str(r['place_bars_exact']) + '/' + str(r['bars']):>9}"
              f"{str(r['staves'][0]) + '/' + str(r['staves'][1]):>7}  {r['clef_read']:<11}"
              f"{str(r['heads_truth']) + '>' + str(r['heads_read']):>10}{r['doubts']:>7}{r['seconds']:>6.0f}")
    print()
    print(f"{'family':<16}{'pieces':>7}{'failed':>7}{'notes':>7}{'place right':>12}{'place F1':>9}{'bars exact':>12}")
    groups: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        groups[r["family"]].append(r)
    def line(label: str, items: list[dict]) -> None:
        done = [r for r in items if "error" not in r]
        truth = sum(r["notes"] for r in done)
        right = sum(r["place"] for r in done)
        read = sum(r["place_read"] for r in done)
        f1 = 2 * right / (truth + read) if truth + read else 0.0
        bars = sum(r["bars"] for r in done)
        exact = sum(r["place_bars_exact"] for r in done)
        print(f"{label:<16}{len(items):>7}{len(items) - len(done):>7}{truth:>7}{right:>12}{f1:>9.3f}"
              f"{str(exact) + '/' + str(bars):>12}")
    for family in sorted(groups):
        line(family, groups[family])
    line("ALL", rows)
    heads: Counter = Counter()
    for r in rows:
        heads.update(r.get("heads", {}))
    right = sum(n for k, n in heads.items() if k.split(">")[0] == k.split(">")[1])
    wrong = {k: n for k, n in heads.items() if k.split(">")[0] != k.split(">")[1]}
    print()
    print(f"noteheads of the notes counted right: {right} as in the key, "
          f"{sum(wrong.values())} not" + (f" ({', '.join(f'{k} {n}' for k, n in sorted(wrong.items()))})"
                                         if wrong else ""))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--picked", type=Path, default=Path("fleet/datasets/pdmx/picked"))
    ap.add_argument("--workdir", type=Path, default=Path("work/percussion"))
    ap.add_argument("--only", default="", help="comma-separated parts of piece names")
    ap.add_argument("--degrade", default="", choices=["", *roundtrip.DEGRADE])
    ap.add_argument("--readings", default=None)
    ap.add_argument("--fresh", action="store_true", help="ignore cached recognition")
    ap.add_argument("--switches", default="", help="engine switches to turn on, comma-separated")
    ap.add_argument("--two", action="store_true", help="copisteria writes, audiveris checks")
    ap.add_argument("--jobs", type=int, default=3)
    ap.add_argument("--tag", default="")
    ap.add_argument("--alone", action="store_true",
                    help="with --two: no second engine, only what the first and its own detections give")
    ap.add_argument("--engraver", default="lilypond", choices=["lilypond", "verovio"],
                    help="who sets the page: LilyPond (every figure before 2026-11-30) or Verovio")
    ap.add_argument("--font", default="", help="Verovio's music font: Leipzig, Bravura, Leland, Gootville, Petaluma")
    args = ap.parse_args()

    pieces = sorted(args.picked.glob("*.mxl"))
    if args.only:
        wanted = args.only.split(",")
        pieces = [p for p in pieces if any(w in p.stem for w in wanted)]
    # `transcribe()` itself defaults to one reading; the command line to three.
    options: dict = {"readings": 3}
    if args.readings:
        options["readings"] = (int(args.readings) if args.readings.isdigit()
                               else args.readings.split(","))
    if args.switches:
        from sheeets.recognize.engines import AudiverisRecognizer
        options["engine"] = AudiverisRecognizer(switches=tuple(args.switches.split(",")))
    if args.two:
        options["two"] = True
    options["engraver"], options["font"], options["alone"] = args.engraver, args.font, args.alone
    args.workdir.mkdir(parents=True, exist_ok=True)
    how = args.degrade or None
    with ThreadPoolExecutor(args.jobs) as pool:
        rows = list(pool.map(lambda p: run_piece(p, args.workdir, how, not args.fresh, options), pieces))
    show(rows)
    tag = args.tag or (("verovio-" if args.engraver == "verovio" else "") + (how or "clean"))
    (args.workdir / f"results-{tag}.json").write_text(json.dumps(rows, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
