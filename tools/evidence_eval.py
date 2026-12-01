"""How an evidence model reads tokenised, labelled pages: each head's accuracy.

    <copisteria-gpu python> tools/evidence_eval.py work/train/tok [--model path.pt] [--only val]
    <copisteria-gpu python> tools/evidence_eval.py - --model run/last.pt --export weights/name.pt

Copisteria's own `train.evaluate`, over the pages `tools/evidence_data.py`
made, without its corruption.  It reads every page in the folder unless
`--only val` (the pieces its training holds back, 2 % by name) or `--only
train`.  This is agreement with the labels symbol by symbol; it is not notes
right in a written file, which `tools/percussion.py` counts.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("data")
    ap.add_argument("--model", default=None)
    ap.add_argument("--only", default="all", choices=["all", "val", "train"])
    ap.add_argument("--windows", type=int, default=600)
    ap.add_argument("--export", default=None,
                    help="write the model alone (weights and shape, no optimiser) to this file and stop")
    args = ap.parse_args()
    import torch
    if args.export:
        # what `copisteria --model` needs and nothing else: tensors and plain data, so it loads weights-only
        ck = torch.load(args.model, map_location="cpu", weights_only=True)
        Path(args.export).parent.mkdir(parents=True, exist_ok=True)
        torch.save({"model": ck["model"], "cfg": ck["cfg"], "step": ck.get("step", 0)}, args.export)
        print("wrote", args.export, "step", ck.get("step"))
        return 0
    from copisteria import read, train
    from copisteria.paths import EVIDENCE
    device = "cuda" if torch.cuda.is_available() else "cpu"
    tr, val = train.load_pages(args.data)
    pages = {"all": tr + val, "val": val, "train": tr}[args.only]
    model = read.load_model(args.model or EVIDENCE, device)
    out = train.evaluate(model, pages, torch.device(device), n_windows=args.windows, strength=0.0)
    print(len(pages), "pages", Path(args.model or EVIDENCE).name)
    print(json.dumps({k: round(float(v), 4) for k, v in out.items()}, indent=None))
    return 0


if __name__ == "__main__":
    sys.exit(main())
