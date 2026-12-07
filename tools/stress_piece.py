"""Write the measuring run's made-up pieces, and their originals, to files.

    python tools/stress_piece.py out/                  # part.musicxml, part.pdf, score.musicxml, score.pdf
    python tools/stress_piece.py out/ --piece part     # the percussionist's part only
    python tools/stress_piece.py out/ --short          # shorter ones, to look at

The pieces are made up: one percussionist's part (`sheeets.stress_part`) and
an eleven-part score (`sheeets.stress`); each module's header lists what it
holds.  The server serves the same bytes at `/api/measure/<piece>.musicxml`
and `/api/measure/<piece>.pdf`, which is where the app's measuring run takes
them.
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from sheeets import stress, stress_part  # noqa: E402


def main() -> None:
    ask = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ask.add_argument("out", type=Path)
    ask.add_argument("--piece", choices=("part", "score", "both"), default="both")
    ask.add_argument("--short", action="store_true", help="4 passages of the part, 24 bars of the score")
    ask.add_argument("--no-pdf", action="store_true", help="the MusicXML only (each PDF takes 10 to 20 s)")
    args = ask.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    made = {"part": lambda: stress_part.musicxml(4 if args.short else stress_part.PASSAGES),
            "score": lambda: stress.musicxml(24 if args.short else stress.BARS)}
    for name in ("part", "score") if args.piece == "both" else (args.piece,):
        music = made[name]()
        (args.out / f"{name}.musicxml").write_bytes(music)
        print(f"{name}.musicxml: {len(music) // 1024} KB")
        if not args.no_pdf:
            began = time.time()
            pdf = stress.original(music)
            (args.out / f"{name}.pdf").write_bytes(pdf)
            print(f"{name}.pdf: {len(pdf) // 1024} KB in {time.time() - began:.1f} s")


if __name__ == "__main__":
    main()
