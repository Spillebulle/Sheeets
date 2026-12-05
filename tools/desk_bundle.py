"""The editor's Python, packed for the app to run on the device.

    python tools/desk_bundle.py

writes `app/public/desk/sheeets.zip`: `app/src/desk/boot.py` and every module
of `sheeets` the editor's desk uses, found by importing it the way the device
does.  `npm run build` runs it, so the device has the code the server has.
Any Python will do: nothing but its own library is needed.
"""

from __future__ import annotations

import json
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "src" / "sheeets"
BOOT = ROOT / "app" / "src" / "desk" / "boot.py"
OUT = ROOT / "app" / "public" / "desk" / "sheeets.zip"
# These say what a package holds and import all of it.
EMPTY = ("sheeets/__init__.py", "sheeets/server/__init__.py")

_TRACE = """
import sys, types, json
for name, path in (("sheeets", sys.argv[2]), ("sheeets.server", sys.argv[2] + "/server")):
    made = types.ModuleType(name); made.__path__ = [path]; sys.modules[name] = made
sys.path.insert(0, sys.argv[1])
import boot
print(json.dumps(sorted(m.__file__ for n, m in sys.modules.items()
                        if n.startswith("sheeets.") and getattr(m, "__file__", None))))
"""


def modules() -> list[Path]:
    made = subprocess.run([sys.executable, "-c", _TRACE, str(BOOT.parent), SOURCE.as_posix()],
                          capture_output=True, text=True, encoding="utf-8")
    if made.returncode:
        raise SystemExit(f"The editor cannot run on a device any more:\n{made.stderr}")
    return [Path(p) for p in json.loads(made.stdout)]


def main() -> None:
    OUT.parent.mkdir(parents=True, exist_ok=True)

    def put(name: str, text: str) -> None:
        # The same bytes every time, so that a device keeps what has not changed.
        info = zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0))
        info.compress_type = zipfile.ZIP_DEFLATED
        packed.writestr(info, text)
    with zipfile.ZipFile(OUT, "w") as packed:
        put("boot.py", BOOT.read_text(encoding="utf-8"))
        put("glyphs.json", (BOOT.parent / "glyphs.json").read_text(encoding="utf-8"))
        for name in EMPTY:
            put(name, "")
        for path in modules():
            put(path.relative_to(SOURCE.parent).as_posix(), path.read_text(encoding="utf-8"))
    print(f"{OUT.relative_to(ROOT)}: {OUT.stat().st_size // 1024} kB")


if __name__ == "__main__":
    main()
