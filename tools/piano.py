"""Real scanned piano systems with a known answer, read again from saved readings.

The readings were made once (`NOTES.md`, "Held-out piano systems"): for each
system a folder with `first/`, `second/` and `again/`.  This runs everything
that comes after the engines on them, so a rule can be judged in a minute
where the engines took an hour.  The music and the readings are not in the
repository.

    python tools/piano.py work/olimpic-fresh                 # with the second engine
    python tools/piano.py work/olimpic-fresh --check again   # without it
    python tools/piano.py work/olimpic-fresh --json out.json

Printed: notes right of the key's, bars right, and what the open doubts are
worth: wrong bars some doubt names, wrong bars none does, right bars named.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
SAMPLES = "fleet/datasets/olimpic-scanned/olimpic-1.0-scanned/samples"


def loaded(folder: Path):
    """The `transcribe` that gives back what was read and saved in `folder`."""
    from sheeets.transcribe import Doubt, PageRead, TranscribeResult

    def transcribe(source, out, engine=None, readings=None, workdir=None, **_more):
        here = folder / Path(workdir).name
        made = json.loads((here / "score.doubts.json").read_text(encoding="utf-8"))
        fields = Doubt.__dataclass_fields__
        return TranscribeResult(
            source=str(source), engine=made["engine"], musicxml=here / "score.musicxml",
            report=here / "score.doubts.json", preview=None, parts=made["parts"],
            measures=made["measures"], pages=[PageRead(**page) for page in made["pages"]],
            doubts=[Doubt(**{k: v for k, v in d.items() if k in fields}) for d in made["doubts"]],
            warnings=list(made["warnings"]))
    return transcribe


def one(task: tuple[str, str, str]) -> dict:
    from sheeets import notes, two_engines

    folder, samples, check = Path(task[0]), Path(task[1]), task[2]
    song, _, system = folder.name.partition("_")
    key, image = samples / song / f"{system}.musicxml", samples / song / f"{system}.png"
    two_engines.transcribe = loaded(folder)
    with tempfile.TemporaryDirectory() as temp:
        holder = Path(temp) / "work"
        for name in ("first", "again"):      # the detections and readings the checks open
            if (folder / name).exists():
                shutil.copytree(folder / name, holder / name)
        out = Path(temp) / "score.musicxml"
        result = two_engines.read_with_two_engines(image, out, workdir=holder, reuse=True,
                                                   preview=False, thorough=check == "second")
        truth, read = notes.staves(ET.parse(key)), notes.staves(ET.parse(out))
        flagged = {}
        for d in result.doubts:
            if d.measure is not None and d.part is not None and not d.resolved:
                flagged.setdefault((d.part, d.measure), set()).add(d.staff)
    spare = 0
    if len(read) == len(truth) + 1:          # the edge of the singer's line above the piano
        read, spare = read[1:], 1
    found = notes.compare(truth, read)
    wrong = {(d.staff, d.read_bar) for d in found.differences if d.read_bar is not None}
    named = {(s, b) for s, staff in enumerate(read) for b, bar in enumerate(staff.bars)
             if (which := flagged.get((staff.part, bar.source))) and (None in which or staff.number in which)}
    total = found.total
    return {"name": folder.name, "notes": total.truth, "right": total.exact, "bars": total.bars,
            "bars_right": total.bars_exact, "wrong": len(wrong), "wrong_named": len(wrong & named),
            "right_named": len(named - wrong), "open": sum(1 for d in result.doubts if not d.resolved),
            "spare": spare}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder", type=Path)
    ap.add_argument("--samples", type=Path, default=Path(SAMPLES))
    ap.add_argument("--check", default="second", choices=["second", "again"])
    ap.add_argument("--jobs", type=int, default=8)
    ap.add_argument("--json", type=Path)
    args = ap.parse_args()
    tasks = [(str(p.resolve()), str(args.samples.resolve()), args.check)
             for p in sorted(args.folder.iterdir()) if (p / "first" / "score.musicxml").exists()]
    with ProcessPoolExecutor(args.jobs) as pool:
        rows = list(pool.map(one, tasks))
    if args.json:
        args.json.write_text(json.dumps(rows, indent=1), encoding="utf-8")
    total = {k: sum(r[k] for r in rows) for k in rows[0] if k != "name"}
    print(f"{args.folder.name}, checked by {args.check}: {len(rows)} systems, "
          f"notes {total['right']}/{total['notes']}, bars {total['bars_right']}/{total['bars']}; "
          f"wrong bars {total['wrong']}, of them named {total['wrong_named']}, "
          f"right bars named {total['right_named']}, open doubts {total['open']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
