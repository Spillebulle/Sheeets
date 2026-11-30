"""Labelled pages -> the tokens and targets Copisteria's evidence model trains on.

    <copisteria-gpu python> tools/evidence_data.py work/train/pages work/train/tok --variants clean,scan

Run with a Python that has Copisteria and a CUDA torch (the `copisteria-gpu`
environment; nothing is installed into it and Copisteria's source is not
changed).  `tools/labels.py` made the pages; this runs Copisteria's own
detector and front end over each, and its own `match.targets` gives every
symbol the meaning of the label it lies on.  The output is what its
`python -m copisteria.train --data ... --init models/evidence-2m.pt` reads.

Five things differ from its `training/tokenize.py`, each because these labels
say less than its renderer's did:

*   Only notes, rests and bars are judged.  A beam, a barline or a dynamic has
    no label here, and "no label" must not be learned as "not there": every
    other family's `real` and class targets are left out.
*   A note or rest the detector saw inside a whole-bar or multi-bar rest, where
    nothing is labelled, is left out as well, and so is a bar no label matches.
*   The key of a bar under a percussion clef is not taught.
*   A page whose labels do not lie on its ink is set aside (`lined_up`).
*   The detector is held to float32 on the GPU, as every reading in this
    project is (`NOTES.md`, "Copisteria on a GPU"), unless `--precision
    bfloat16` asks for its own arithmetic.  That reads a bar in fifty
    differently; for pages to learn from it is one more kind of damage, and
    three float32 readers at once filled a 10 GB card and ran at four seconds
    a page.

`--variants` names how each page is degraded before it is read: `clean`, a
grain-and-blur setting from `DAMAGE` (no rotation: the labels would move), or
`damaged` for one of those settings chosen by the page's name.
"""
from __future__ import annotations

import argparse
import json
import sys
import traceback
import zlib
from pathlib import Path

import numpy as np

# name: (blur radius, noise sigma, black level, white level) -- tools/roundtrip.DEGRADE without the turn
DAMAGE = {
    "scan": (0.6, 6.0, 30, 235),
    "photocopy": (1.0, 14.0, 55, 215),
    "soft": (1.4, 9.0, 40, 225),
}
JUDGED = ("note", "rest", "measure")
IGNORE = -100


def damaged(image, how: str, seed: int):
    from PIL import Image, ImageFilter
    if how == "clean":
        return image
    blur, sigma, black, white = DAMAGE[how]
    rng = np.random.default_rng(seed)
    array = np.asarray(image.filter(ImageFilter.GaussianBlur(blur)), dtype=np.float32)
    array = black + array * (white - black) / 255.0
    array += rng.normal(0.0, sigma, array.shape)
    return Image.fromarray(np.clip(array, 0, 255).astype("uint8"))


def targets(layout, labels: dict) -> dict:
    """Copisteria's `match.targets`, with what these labels cannot vouch for left out."""
    from copisteria import match
    T = match.targets(layout, labels)
    zones = labels.get("ignore") or []
    states = match.bar_states(labels)
    for s in layout.syms:
        # A bar under a percussion clef has no key to set.  Whether its renderer
        # called that "C major" or "nothing" is not known (its model gives the
        # first bar of such a page a key 3 times in 4), so it is not taught.
        if s.fam == "measure" and (states.get(T["gt_id"][s.i]) or {}).get("clef") == "perc":
            T["key"][s.i] = IGNORE
        if s.synthetic:
            continue
        if s.fam not in JUDGED:
            T["real"][s.i] = T["cls"][s.i] = IGNORE
        elif T["real"][s.i] == 0:
            inside = any(z[0] <= s.cx <= z[2] and z[1] - 20 <= s.cy <= z[3] + 20 for z in zones)
            if s.fam == "measure" or inside:
                T["real"][s.i] = IGNORE
    return T


def page_tokens(det, image, labels: dict) -> tuple[dict | None, dict]:
    from copisteria import features, front
    from copisteria.detect import Detector, imgsz_for
    arr, s = Detector.prepare(image, imgsz_for(float(labels.get("staff_space") or 0), max(image.width, image.height)))
    dets = det.run_array(np.asarray(arr), float(s))
    if det.device.startswith("cuda"):      # several of these share one card; keep only what a page needs
        det.torch.cuda.empty_cache()
    L = front.build(dets, image.width, image.height, image=image.convert("L"))
    if not L.staves:
        return None, {"empty": 1}
    a = features.page_arrays(L)
    if len(a["sym"]) == 0:
        return None, {"empty": 1}
    T = targets(L, labels)
    a.update(features.target_arrays(a, T))
    notes = [e for e in labels["elements"] if e["type"] == "note"]
    fam = {s.i: s.fam for s in L.syms}
    seen = sum(1 for i in a["sym"] if fam[int(i)] == "note" and T["real"][int(i)] == 1)
    ghosts = sum(1 for i in a["sym"] if fam[int(i)] == "note" and T["real"][int(i)] == 0)
    stats = {"pages": 1, "notes": len(notes), "notes_seen": seen, "note_ghosts": ghosts,
             "staves": len(L.staves), "staves_drawn": len(labels.get("staves", []))}
    a["meta"] = np.array(json.dumps({"source": labels.get("source", ""), "staves": len(L.staves),
                                     "gt_staves": len(labels.get("staves", [])), "n_gt": T["n_gt"],
                                     "n_matched": T["n_matched"], "sp": L.sp}))
    return a, stats


def lined_up(arrays: dict) -> bool:
    """Whether a page's labels lie on its ink.

    The labels come from LilyPond's SVG and the picture from its PDF, and the
    two are not always one layout: text is measured by another font, a title
    is a little taller, a line of sticking a little wider, and every system
    after it sits somewhere else.  On the first 4,191 pages 143 held 19,518
    of all 20,273 "ghost" notes -- noteheads the labels did not cover --
    which would have been taught as not there.  A page is kept only when its
    labels and the detector's symbols agree as an aligned page's do: nine in
    ten labels matched, no more than one note in twenty a ghost, and the
    staff position the detector read the label's on 19 notes of 20 (it is
    right on 999 of 1,000 where a page is aligned).
    """
    from copisteria.vocab import FAMILIES
    note = arrays["fam"] == FAMILIES.index("note")
    real, ghost = (arrays["t_real"] == 1) & note, (arrays["t_real"] == 0) & note
    meta = json.loads(str(arrays["meta"]))
    if meta["n_matched"] < 0.9 * meta["n_gt"]:
        return False
    if ghost.sum() >= 5 and ghost.sum() > 0.05 * (real.sum() + ghost.sum()):
        return False
    judged = real & (arrays["t_pos"] != IGNORE)
    wrong = (arrays["t_pos"][judged].astype(int) - 24 != arrays["pos_v"][judged].astype(int)).sum()
    return not (wrong >= 5 and wrong > 0.05 * judged.sum())


def sift(out: Path) -> None:
    """Move the token files of pages that are not lined up into `set-aside/`."""
    aside = out.parent / "set-aside"
    aside.mkdir(parents=True, exist_ok=True)
    kept = moved = 0
    for path in sorted(out.glob("*.npz")):
        with np.load(path) as z:
            good = lined_up({k: z[k] for k in ("fam", "t_real", "t_pos", "pos_v", "meta")})
        if good:
            kept += 1
        else:
            path.replace(aside / path.name)
            moved += 1
    print(kept, "pages kept,", moved, "set aside as not lined up")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("pages", type=Path, help="a folder of pieces, each with pageNNN.png and pageNNN.labels.json")
    ap.add_argument("out", type=Path, help="where the token files go (a `t-...` folder is made in it)")
    ap.add_argument("--variants", default="clean,damaged")
    ap.add_argument("--tranche", default="t-percussion")
    ap.add_argument("--device", default="cuda")
    ap.add_argument("--precision", default="float32", choices=["float32", "bfloat16"],
                    help="the detector's arithmetic on a GPU; bfloat16 is its own default and far quicker")
    ap.add_argument("--reverse", action="store_true", help="from the last page back (a second run meets the first)")
    ap.add_argument("--shard", default="0/1", help="i/n: every n-th page from the i-th, to run n at once")
    ap.add_argument("--sift", action="store_true", help="only set aside the token files of pages not lined up")
    args = ap.parse_args()
    if args.sift:
        sift(args.out / args.tranche)
        return 0

    import torch
    if args.device == "cuda" and args.precision == "float32":     # as the reader is held to (copisteria-safe.py)
        _autocast = torch.autocast

        def autocast(*a, **k):
            k["enabled"] = False
            return _autocast(*a, **k)

        torch.autocast = autocast
    from PIL import Image

    from copisteria.detect import Detector
    det = Detector(device=args.device)
    out = args.out / args.tranche
    out.mkdir(parents=True, exist_ok=True)
    total: dict[str, int] = {}
    variants = args.variants.split(",")
    pages = sorted(args.pages.glob("*/page*.labels.json"))
    part, _, parts = args.shard.partition("/")
    pages = [p for n, p in enumerate(pages) if n % int(parts or 1) == int(part or 0)]
    if args.reverse:
        pages.reverse()
    for n, path in enumerate(pages):
        piece = path.parent.name
        png = path.with_name(path.name.replace(".labels.json", ".png"))
        try:
            labels = json.loads(path.read_text(encoding="utf-8"))
            labels["source"] = piece
            clean = Image.open(png).convert("L")
            for how in variants:
                if how == "damaged":        # one of the settings, by the page's name
                    how = sorted(DAMAGE)[zlib.crc32(f"{piece}/{png.stem}".encode()) % len(DAMAGE)]
                target = out / f"{piece}-{png.stem}-{how}.npz"
                if target.exists() or (args.out / "set-aside" / target.name).exists():
                    continue
                arrays, stats = page_tokens(det, damaged(clean, how, zlib.crc32(f"{piece}{png.stem}".encode())),
                                            labels)
                for k, v in stats.items():
                    total[k] = total.get(k, 0) + v
                if arrays is not None:
                    if not lined_up(arrays):
                        total["not_lined_up"] = total.get("not_lined_up", 0) + 1
                        aside = args.out / "set-aside"
                        aside.mkdir(parents=True, exist_ok=True)
                        target = aside / target.name
                    np.savez_compressed(target, **arrays)
        except Exception:
            total["errors"] = total.get("errors", 0) + 1
            if total["errors"] <= 5:
                print(piece, png.name, traceback.format_exc(limit=2), flush=True)
        if n % 50 == 0:
            print(n, "of", len(pages), total, flush=True)
    print("done", total, flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
