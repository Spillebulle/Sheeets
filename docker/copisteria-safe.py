"""Run copisteria's pipeline with every checkpoint held to weights-only loading.

Its source calls torch.load(..., weights_only=False), which would let a
checkpoint run code when it is opened.  Forcing True means a checkpoint holding
anything but tensors and plain data fails instead of executing.
"""
import runpy
import sys

import torch

_load = torch.load


def safe_load(*args, **kwargs):
    kwargs["weights_only"] = True
    return _load(*args, **kwargs)


torch.load = safe_load
sys.argv = ["copisteria.pipeline", *sys.argv[1:]]
runpy.run_module("copisteria.pipeline", run_name="__main__", alter_sys=True)
