"""Write the list of percussion instruments the app has (its names, its search
and its picker) from `sheeets.instruments`, which is where it is kept.

    python tools/instruments.py

`tests/test_instruments.py` says when it has to be run.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from sheeets import instruments, sounding  # noqa: E402

TO = ROOT / "app" / "src" / "lib" / "instruments.json"


def text() -> str:
    lines = ",\n".join(json.dumps({**one, "heard": sounding.heard(one["key"])}, ensure_ascii=False) for one in instruments.listed())
    return f"[\n{lines}\n]\n"


if __name__ == "__main__":
    TO.write_text(text(), encoding="utf-8", newline="\n")
    print(f"{len(instruments.ALL)} instruments in {TO}")
