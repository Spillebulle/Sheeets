"""The engraved sets of the reading campaign, each run in chunks in separate
processes (`tools/percussion.py --jobs` is threads, and the Python half of
a reading holds the interpreter lock: four processes ran a set about three
times faster, NOTES "A fifth reading round").

    python -I tools/campaign_eng.py --code D:/sheeets-work/snap/<sha> --root D:/sheeets-work/eng/r0 \
        --set dev45=C:/Users/spill/Code/Sheeets/fleet/datasets/pdmx/picked:dev45-rr5 \
        --set h4=<root>/h4-new3-alone/picked:h4-new3 --chunks 4 --parallel 6

Each set is read twice, as the server reads (`--two --alone`) and with both
engines (`--two`), each mode in its own copy of the set's cache
(`<root>/<folder>-alone`, `<root>/<folder>-two`): the two modes write the
same file names.  Every chunk's results are joined into
`results-clean.json` in the copy, and the totals printed: notes right by
place and bars exact, the figures `percussion_compare.py --bars` starts from.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path


def pieces_of(picked: Path) -> list[str]:
    return sorted(p.stem for p in picked.glob("*.mxl"))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--code", required=True, help="the snapshot whose tools/percussion.py reads")
    ap.add_argument("--root", required=True, help="where the copies of the caches are")
    ap.add_argument("--set", action="append", required=True, help="name=picked-folder:copy-prefix")
    ap.add_argument("--modes", default="alone,two")
    ap.add_argument("--chunks", type=int, default=4)
    ap.add_argument("--parallel", type=int, default=6)
    ap.add_argument("--after-pid", default="",
                    help="a pid file: wait until that process has ended (the backup-set chain)")
    ap.add_argument("--copisteria", default="", help="SHEEETS_COPISTERIA for pages not cached")
    ap.add_argument("--sealed", action="store_true",
                    help="a set nobody scores yet: print no totals; the chunks' logs go to sealed/")
    args = ap.parse_args(argv)
    root = Path(args.root)
    if args.after_pid:
        import psutil
        try:
            pid = int(Path(args.after_pid).read_text().strip())
        except (OSError, ValueError):
            pid = None
        if pid and psutil.pid_exists(pid):
            print(f"{time.strftime('%H:%M:%S')} waiting for pid {pid} to end", flush=True)
            while psutil.pid_exists(pid):
                time.sleep(60)
            print(f"{time.strftime('%H:%M:%S')} pid {pid} has ended", flush=True)
    if args.copisteria:
        import os
        os.environ["SHEEETS_COPISTERIA"] = args.copisteria
    tool = Path(args.code) / "tools" / "percussion.py"
    work: list[tuple[str, str, Path, list[str], int]] = []
    for spec in args.set:
        name, rest = spec.split("=", 1)
        picked, prefix = rest.rsplit(":", 1)
        names = pieces_of(Path(picked))
        for mode in args.modes.split(","):
            for k in range(args.chunks):
                work.append((name, mode, Path(picked), names[k::args.chunks], k))

    def one(job) -> tuple:
        name, mode, picked, names, k = job
        copy = root / f"{prefix_of(args.set, name)}-{mode}"
        (copy / "sealed").mkdir(parents=True, exist_ok=True)
        log = copy / ("sealed" if args.sealed else "") / f"campaign-chunk{k}.log"
        cmd = [sys.executable, "-I", str(tool), "--picked", str(picked), "--workdir", str(copy),
               "--two", "--only", ",".join(names), "--tag", f"clean-chunk{k}", "--jobs", "1"]
        if mode == "alone":
            cmd.append("--alone")
        t = time.time()
        with open(log, "w", encoding="utf-8") as fh:
            code = subprocess.call(cmd, stdout=fh, stderr=subprocess.STDOUT)
        print(f"{time.strftime('%H:%M:%S')} {name} {mode} chunk {k}: exit {code}, {time.time() - t:.0f} s",
              flush=True)
        return name, mode, code

    with ThreadPoolExecutor(args.parallel) as pool:
        list(pool.map(one, work))
    for spec in args.set:
        name = spec.split("=", 1)[0]
        for mode in args.modes.split(","):
            copy = root / f"{prefix_of(args.set, name)}-{mode}"
            rows = []
            for k in range(args.chunks):
                f = copy / f"results-clean-chunk{k}.json"
                if f.exists():
                    rows += json.loads(f.read_text(encoding="utf-8"))
            (copy / "results-clean.json").write_text(json.dumps(rows, indent=1), encoding="utf-8")
            done = [r for r in rows if "error" not in r]
            if args.sealed:
                print(f"{name} {mode}: {len(rows)} pieces read, {len(rows) - len(done)} failed (sealed: "
                      "no totals)")
                continue
            print(f"{name} {mode}: {len(rows)} pieces, {len(rows) - len(done)} failed "
                  f"({', '.join(r['name'] for r in rows if 'error' in r)}); notes right "
                  f"{sum(r['place'] for r in done)} of {sum(r['notes'] for r in done)}, bars exact "
                  f"{sum(r['place_bars_exact'] for r in done)} of {sum(r['bars'] for r in done)}")
    return 0


def prefix_of(sets: list[str], name: str) -> str:
    for spec in sets:
        n, rest = spec.split("=", 1)
        if n == name:
            return rest.rsplit(":", 1)[1]
    raise KeyError(name)


if __name__ == "__main__":
    raise SystemExit(main())
