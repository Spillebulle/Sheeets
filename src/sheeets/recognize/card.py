"""Whether the graphics card an engine was told to use can be used now.

`COPISTERIA_DEVICE=cuda` says the first engine reads on the card.  The card can
go away under a running container (NOTES.md, "The card that went away"): the
device files are still there and nothing is said until something opens them.
So it is asked here the way the engine's own library asks, by starting CUDA and
counting cards, in a process of its own because CUDA keeps its first answer for
as long as a process lives.  0.01 to 0.06 s on lin-fridge-01, and no memory on
the card.
"""

from __future__ import annotations

import os
import subprocess
import sys

_ASK = """
import ctypes, sys
try:
    cuda = ctypes.CDLL("nvcuda.dll" if sys.platform == "win32" else "libcuda.so.1")
except OSError:
    sys.exit("the NVIDIA driver's library is not here")
answer, cards = cuda.cuInit(0), ctypes.c_int(0)
if answer == 0:
    answer = cuda.cuDeviceGetCount(ctypes.byref(cards))
if answer or not cards.value:
    sys.exit(f"CUDA finds no card (error {answer})")
"""
SECONDS = 60


class CardGone(BaseException):
    """The card is not there, and the engine was told to read on it.

    A BaseException, like the worker's `LostJob`: the engines and the joining
    catch Exception broadly, and a lost card must stop the reading, not become
    a page that failed or, as until 2026-12-31, a page read on the processor
    with nothing said.
    """


def wanted() -> bool:
    return os.environ.get("COPISTERIA_DEVICE", "").strip().lower() == "cuda"


def missing() -> str:
    """Why the card cannot be used; empty where it can."""
    try:
        asked = subprocess.run([sys.executable, "-c", _ASK], capture_output=True, text=True,
                               encoding="utf-8", errors="replace", timeout=SECONDS)
    except subprocess.TimeoutExpired:
        return f"the card did not answer in {SECONDS} seconds"
    if asked.returncode == 0:
        return ""
    said = [line.strip() for line in asked.stderr.splitlines() if line.strip()]
    return (said[-1] if said else f"asking for the card stopped with exit status {asked.returncode}")[:200]
