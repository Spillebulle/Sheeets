"""A set of drawn PDFs made into pictures, so the scan path can be graded.

A scan has no drawing, so nothing read off one can be held against an answer.
The backup set's drawn pieces have one: their own drawing.  This makes each of
them an image-only PDF of the same page size (nothing moved, so the original's
drawing still lies on the picture the first engine reads), optionally with a
scanner's blur, grain and squeezed grey range, and writes a set folder that
`backup_set.py read` reads like any other.  `backup_set.py score --drawing
<the original set>` then grades the reading against the original drawing.

No rotation: a turned page would no longer lie under its drawing, and the
grading is the point.  So this is easier than a real scan of the same page in
one way more than `roundtrip.degrade` already says (no show-through, binding
shadow, curl or pencil).

    python tools/raster_set.py --set D:/sheeets-work/backup-set \
        --out D:/sheeets-work/raster-clean --how clean
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

# name: (dpi, blur radius, noise sigma, black level, white level); roundtrip's
# "scan" and "photocopy" without their rotation.
HOW = {
    "clean": (300, 0.0, 0.0, 0, 255),
    "scan": (300, 0.6, 6.0, 30, 235),
    "photocopy": (300, 1.0, 14.0, 55, 215),
}


def picture(page, how: str, rng):
    """One page as the scanner would give it: a grey picture of the page's
    visible area at the set's resolution."""
    import numpy as np
    import pymupdf
    from PIL import Image, ImageFilter

    dpi, blur, sigma, black, white = HOW[how]
    pix = page.get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY, alpha=False)
    image = Image.frombytes("L", (pix.width, pix.height), pix.samples)
    if blur:
        image = image.filter(ImageFilter.GaussianBlur(blur))
    if (black, white, sigma) == (0, 255, 0.0):
        return image
    array = np.asarray(image, dtype=np.float32)
    array = black + array * (white - black) / 255.0
    if sigma:
        array += rng.normal(0.0, sigma, array.shape)
    return Image.fromarray(np.clip(array, 0, 255).astype("uint8"))


def rasterise(source: Path, target: Path, how: str, seed: int) -> int:
    """`source` as an image-only PDF at `target`, page for page, each page the
    size of the original's visible area.  Returns the number of pages."""
    import io

    import numpy as np
    import pymupdf

    rng = np.random.default_rng(seed)
    out = pymupdf.open()
    with pymupdf.open(source) as document:
        for page in document:
            image = picture(page, how, rng)
            buffer = io.BytesIO()
            image.save(buffer, format="PNG", optimize=False)
            sheet = out.new_page(width=page.rect.width, height=page.rect.height)
            sheet.insert_image(sheet.rect, stream=buffer.getvalue())
    target.parent.mkdir(parents=True, exist_ok=True)
    out.save(target, deflate=True)
    count = out.page_count
    out.close()
    return count


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--set", required=True, help="the backup set (manifest.json, pdf/)")
    ap.add_argument("--out", required=True, help="the new set's folder")
    ap.add_argument("--how", choices=sorted(HOW), default="clean")
    ap.add_argument("--classes", default="drawn,font-drawn")
    ap.add_argument("--side", default="all", help="finding, held-out or all")
    ap.add_argument("--seed", type=int, default=20261210)
    args = ap.parse_args(argv)

    root, out = Path(args.set), Path(args.out)
    wanted = {c for c in args.classes.split(",") if c}
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    pieces = [p for p in manifest["pieces"] if p["klass"] in wanted
              and (args.side == "all" or p["side"] == args.side)]
    for k, p in enumerate(pieces):
        target = out / "pdf" / f"{p['id']}.pdf"
        if target.exists():
            continue
        pages = rasterise(root / "pdf" / f"{p['id']}.pdf", target, args.how, args.seed + k)
        print(f"{p['id']}: {pages} pages", flush=True)
    made = dict(manifest, pieces=pieces, raster={"from": str(root), "how": args.how,
                                                  "dpi": HOW[args.how][0], "seed": args.seed})
    (out / "manifest.json").write_text(json.dumps(made, indent=1), encoding="utf-8")
    print(f"{len(pieces)} pieces into {out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
