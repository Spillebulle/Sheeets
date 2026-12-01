"""The application icon, from the palette rather than by hand.

    python tools/make_icons.py            # needs `npm ci` in app/ first

The house mark (STYLE-GUIDE section 11, as Brokey and Umber draw theirs): a
rounded square in the app's accent with one white Lucide glyph in it.  The
accent is read out of the interface's own `tokens.css`, so the icon cannot
drift from the app; the glyph is Lucide's `music`, copied from
@lucide/svelte 1.71.0 (ISC).

Writes `app/src-tauri/icons/app-icon.png` (1024 px, the one drawing) and has
`tauri icon` make from it the five files the bundlers name.  Everything else
`tauri icon` writes (Store logos, .icns, iOS and Android sets) is removed
again: nothing here ships them, and the release workflow runs `tauri icon`
itself after `tauri android init`, which is when the launcher icons have a
project to go into.
"""
from __future__ import annotations

import math
import re
import shutil
import struct
import subprocess
import sys
from pathlib import Path

import pymupdf  # already a dependency: it draws the SVG

ROOT = Path(__file__).resolve().parent.parent
TOKENS = ROOT / "app/src/styles/tokens.css"
OUT = ROOT / "app/src-tauri/icons/app-icon.png"

SIZE = 1024
RADIUS = 0.22          # of the side, as the siblings' tiles
GLYPH_SHARE = 0.62     # of the side; looked at from 32 px up
GLYPH = ('<path d="M21 16V3a1 1 0 0 0-1.28-.96l-10 2.917a1 1 0 0 0-.72.96V19"/>'
         '<circle cx="18" cy="16" r="3"/><circle cx="6" cy="19" r="3"/>')
# The glyph's own ink is not centred in Lucide's 24-unit box (it spans x 3 to
# 21 and y 2 to 22), so the box is, and that is how every Lucide icon sits.


def oklch_to_srgb(L: float, C: float, h: float) -> tuple[int, int, int]:
    """Björn Ottosson's OKLab, the transform CSS Color 4 specifies."""
    a, b = C * math.cos(math.radians(h)), C * math.sin(math.radians(h))
    l, m, s = ((L + 0.3963377774 * a + 0.2158037573 * b) ** 3,
               (L - 0.1055613458 * a - 0.0638541728 * b) ** 3,
               (L - 0.0894841775 * a - 1.2914855480 * b) ** 3)

    def gamma(x: float) -> int:
        x = min(1.0, max(0.0, x))
        return round((1.055 * x ** (1 / 2.4) - 0.055 if x > 0.0031308 else 12.92 * x) * 255)

    return (gamma(4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s),
            gamma(-1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s),
            gamma(-0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s))


def accent() -> tuple[int, int, int]:
    """The dark theme's accent, `oklch(0.674 0.101 var(--accent-h))`."""
    found = re.search(r"--accent-h:\s*([0-9.]+)", TOKENS.read_text(encoding="utf-8"))
    if not found:
        sys.exit("tokens.css has no --accent-h")
    return oklch_to_srgb(0.674, 0.101, float(found.group(1)))


def svg() -> str:
    span = SIZE * GLYPH_SHARE
    k, at = span / 24, (SIZE - span) / 2
    r, g, b = accent()
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{SIZE}" height="{SIZE}" viewBox="0 0 {SIZE} {SIZE}">'
            f'<rect width="{SIZE}" height="{SIZE}" rx="{SIZE * RADIUS}" fill="rgb({r},{g},{b})"/>'
            f'<g transform="translate({at} {at}) scale({k})" fill="none" stroke="#fff" stroke-width="1.5" '
            f'stroke-linecap="round" stroke-linejoin="round">{GLYPH}</g></svg>')


KEPT = {"app-icon.png", "32x32.png", "128x128.png", "128x128@2x.png", "icon.png", "icon.ico"}


def largest_first(path: Path) -> None:
    """Put an .ico's biggest image first in its directory.

    Tauri takes a window's icon from the first entry and looks no further
    (`tauri-codegen`, `new_ico`); Brokey measured the result of a small one
    being first, a 16 px icon stretched across the taskbar.  An entry holds
    its own offset, so reordering the directory moves no image data.
    """
    data = bytearray(path.read_bytes())
    count = struct.unpack_from("<H", data, 4)[0]
    entries = [bytes(data[6 + i * 16: 22 + i * 16]) for i in range(count)]
    entries.sort(key=lambda e: e[0] or 256, reverse=True)   # width; 0 stands for 256
    data[6: 6 + count * 16] = b"".join(entries)
    path.write_bytes(bytes(data))


def main() -> int:
    page = pymupdf.open(stream=svg().encode(), filetype="svg")[0]
    pix = page.get_pixmap(alpha=True)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    pix.save(OUT)
    print(f"wrote {OUT.relative_to(ROOT)} ({pix.width} x {pix.height}), accent rgb{accent()}")
    npx = shutil.which("npx")
    if npx is None:
        sys.exit("npx is not on PATH; the other sizes were not made")
    subprocess.run([npx, "tauri", "icon", str(OUT)], cwd=ROOT / "app", check=True,
                   stdout=subprocess.DEVNULL)
    for extra in OUT.parent.iterdir():
        if extra.name not in KEPT:
            shutil.rmtree(extra) if extra.is_dir() else extra.unlink()
    largest_first(OUT.parent / "icon.ico")
    print("kept: " + ", ".join(sorted(KEPT)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
