"""One doubt that is about many bars for one cause: an odd notehead on one line of a staff was 149 doubts.

It names its bars in `bars` (their places in its part, from 0, ascending) with `measure` the first of them, as a
doubt of one bar has it, so that whatever knows only `measure` shows it there.  `heads` are the notes it means, as
[bar, pitch as the file has it, onset in quarters], and `shape` the notehead the original prints there, where that
was told.  A doubt of one bar has no `bars`.
"""

from __future__ import annotations

from typing import Callable, Mapping


def of(doubt: Mapping) -> list[int]:
    """Every bar a doubt is about; none where it names no bar."""
    bars = doubt.get("bars")
    if isinstance(bars, (list, tuple)) and bars:
        return [int(b) for b in bars]
    return [] if doubt.get("measure") is None else [int(doubt["measure"])]


def moved(doubt: dict, where: Callable[[int], int | None]) -> bool:
    """`doubt`, where it is about many bars, at the bars they are now, in place: `where` gives a bar's place,
    None for one that is gone.  `measure` is the first left, None where none is; its number is the caller's to
    set.  False for a doubt of one bar, whose `measure` is the caller's too.  The bars that repeat it under a
    sign (`repeats`) are moved either way."""
    if isinstance(doubt.get("repeats"), list):
        doubt["repeats"] = sorted({at for b in doubt["repeats"] if (at := where(b)) is not None}) or None
    bars = doubt.get("bars")
    if not isinstance(bars, list) or not bars:
        return False
    at = {b: where(b) for b in bars}
    now = sorted({b for b in at.values() if b is not None})
    if isinstance(doubt.get("heads"), list):
        doubt["heads"] = sorted([at[h[0]], *h[1:]] for h in doubt["heads"] if at.get(h[0]) is not None)
    doubt["measure"] = now[0] if now else None
    if len(now) > 1:
        doubt["bars"] = now
    else:
        del doubt["bars"]
    return True
