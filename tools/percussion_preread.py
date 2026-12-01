"""Copisteria over a whole work folder, a piece's pages in one process.

    python tools/percussion_preread.py work/dev45-new --model weights.pt [--jobs 4]

`CopisteriaRecognizer` starts Copisteria once a page, and most of a page's
fourteen seconds is Python starting and two models loading (`NOTES.md`,
"Copisteria on a GPU").  Its pipeline takes many pages in one call.  For a
benchmark that reads hundreds of pages this fills each piece's `first/xml`
and `again/xml` the way the recogniser would have -- the same images, the
same command, the same stamp of which evidence model read them -- so that
`tools/percussion.py --two` then finds every page read.  A page this leaves
out is simply read by the tool later.

It reads only pages already rasterised and turned level by an earlier run
(`first/pages/pageNNN-deskew*.png`), which is what a folder made by
`tools/percussion_recopy.sh` holds.
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path


def images(pages: Path) -> list[Path]:
    """The pages the first engine was given: drawn round (`-deskew-oneline`)
    where a piece has any, otherwise turned level (`-deskew`)."""
    drawn = sorted(pages.glob("page*-deskew-oneline.png"))
    return drawn or sorted(pages.glob("page*-deskew.png"))


def read(folder: Path, model: str, detector: str) -> str:
    todo = images(folder / "pages")
    if not todo:
        return f"{folder}: no pages"
    out = folder / "xml"
    out.mkdir(parents=True, exist_ok=True)
    stamp = out / "evidence-model.txt"
    if model:
        stamp.write_text(Path(model).name, encoding="utf-8")
    command = os.environ.get("SHEEETS_COPISTERIA", "copisteria")
    run = subprocess.run(
        [shutil.which(command) or command, *[str(p.resolve()) for p in todo], "--out", str(out.resolve()),
         *(["--detector", detector] if detector else []),
         *(["--model", str(Path(model).resolve())] if model else [])],
        capture_output=True, text=True, encoding="utf-8", errors="replace")
    done = sum(1 for p in todo if (out / f"{p.stem}.musicxml").exists())
    return f"{folder}: {done} of {len(todo)} pages" + ("" if run.returncode == 0 else " (it stopped early)")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("workdir", type=Path)
    ap.add_argument("--model", default="")
    ap.add_argument("--jobs", type=int, default=4)
    ap.add_argument("--tags", default="clean,photocopy")
    args = ap.parse_args()
    jobs = []
    for piece in sorted(p for p in args.workdir.iterdir() if p.is_dir()):
        for tag in args.tags.split(","):
            for reading, detector in (("first", ""), ("again", "2m")):
                folder = piece / f"two-{tag}" / reading
                if (folder / "pages").is_dir() and not any((folder / "xml").glob("*.musicxml")):
                    jobs.append((folder, args.model, detector))
    with ThreadPoolExecutor(args.jobs) as pool:
        for n, line in enumerate(pool.map(lambda j: read(*j), jobs)):
            if "stopped" in line or n % 20 == 0:
                print(n, "of", len(jobs), line, flush=True)
    print(len(jobs), "folders read")
    return 0


if __name__ == "__main__":
    sys.exit(main())
