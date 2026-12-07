"""Write the measuring run's stress piece, and its original, to files.

    python tools/stress_piece.py out/            # stress.musicxml and stress.pdf
    python tools/stress_piece.py out/ --bars 24  # a shorter one, to look at

The piece is made up (`sheeets.stress`, whose header lists what it holds);
the server serves the same bytes at `/api/measure/stress.musicxml` and
`/api/measure/stress.pdf`, which is where the app's measuring run takes it.
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from sheeets import stress  # noqa: E402


def main() -> None:
    ask = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ask.add_argument("out", type=Path)
    ask.add_argument("--bars", type=int, default=stress.BARS)
    ask.add_argument("--no-pdf", action="store_true", help="the MusicXML only (the PDF takes about 15 s)")
    args = ask.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    music = stress.musicxml(args.bars)
    (args.out / "stress.musicxml").write_bytes(music)
    print(f"stress.musicxml: {len(music) // 1024} KB, {args.bars} bars, {len(stress.PARTS)} parts")
    if not args.no_pdf:
        began = time.time()
        pdf = stress.original(music)
        (args.out / "stress.pdf").write_bytes(pdf)
        print(f"stress.pdf: {len(pdf) // 1024} KB in {time.time() - began:.1f} s")


if __name__ == "__main__":
    main()
