"""Run copisteria's pipeline with every checkpoint held to weights-only loading.

Its source calls torch.load(..., weights_only=False), which would let a
checkpoint run code when it is opened.  Forcing True means a checkpoint holding
anything but tensors and plain data fails instead of executing.

COPISTERIA_DEVICE says where it runs: "cpu" (the default, whichever torch is
installed) or "cuda".  Left alone, its detector takes a GPU whenever torch can
see one and its reader only when told to, so a CUDA torch would quietly move
half of it; here both go where the variable says.

On a GPU its source also changes arithmetic, from float32 to bfloat16, and
that changes what it reads (NOTES.md, "Copisteria on a GPU").  Every figure
in this project was measured on float32, so a GPU is held to float32 here
unless COPISTERIA_PRECISION=bfloat16 asks for its own.

Its front end can find one staff twice, and can lose a barline its detector
saw, with the bar behind it.  `one_staff.py` and `bar_ends.py`, which have to
lie beside this file (`src/sheeets/recognize/` of this project), see to those.
"""
import os
import runpy
import sys
from pathlib import Path

import torch

_load = torch.load


def safe_load(*args, **kwargs):
    kwargs["weights_only"] = True
    return _load(*args, **kwargs)


torch.load = safe_load

device = os.environ.get("COPISTERIA_DEVICE", "cpu").strip().lower() or "cpu"
precision = os.environ.get("COPISTERIA_PRECISION", "float32").strip().lower() or "float32"
if device not in ("cpu", "cuda"):
    sys.exit(f"COPISTERIA_DEVICE is {device!r}; it can be cpu or cuda")
if precision not in ("float32", "bfloat16"):
    sys.exit(f"COPISTERIA_PRECISION is {precision!r}; it can be float32 or bfloat16")
if device == "cuda" and not torch.cuda.is_available():
    sys.exit("COPISTERIA_DEVICE is cuda and this torch can see no GPU")
if device == "cpu":
    torch.cuda.is_available = lambda: False
elif precision == "float32":
    # The two places its source reaches for bfloat16: an autocast round the
    # detector, and the dtype the reader hands its `basis`.
    _autocast = torch.autocast

    def autocast(*args, **kwargs):
        kwargs["enabled"] = False
        return _autocast(*args, **kwargs)

    torch.autocast = autocast
    from copisteria.model import EvidenceNet

    _basis = EvidenceNet.basis
    EvidenceNet.basis = staticmethod(lambda b, dtype: _basis(b, torch.float32))

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bar_ends  # noqa: E402
import one_staff  # noqa: E402

from copisteria import front  # noqa: E402

one_staff.patch(front)
bar_ends.patch(front)
sys.path.pop(0)

argv = sys.argv[1:]
if "--device" not in argv:
    argv = [*argv, "--device", device]
sys.argv = ["copisteria.pipeline", *argv]
runpy.run_module("copisteria.pipeline", run_name="__main__", alter_sys=True)
