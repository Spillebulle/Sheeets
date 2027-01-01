"""A rest's length worked out from the boxed bar numbers after it.

Many parts box the bar's own number instead of a letter.  Where a rest's
count could not be read and was left as one bar, every such number after it
stands on a bar that is the same few too low, and every one before it is
right: the rest is longer by exactly that.  As with the numbers at the heads
of the lines (`reconcile`), one unread count is solved for and nothing that
was read is changed.

Written only where nothing else can be the reason: the marks before the rest,
if any, stand on their own numbers; AGREE or more after it, up to the next
count not read, are all off by the same; and no other bar is said to be
missing between the last right mark and the first wrong one.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from typing import Sequence

AGREE = 3
RESOLVED = "set as the boxed bar numbers after it want"


def marks(part: ET.Element) -> list[tuple[int, int]]:
    """(measure index, the number boxed there) of each mark that is a number."""
    out = []
    for index, measure in enumerate(part.findall("measure")):
        for node in measure.iter("rehearsal"):
            text = "".join(node.itertext()).strip()
            if text.isdigit():
                out.append((index, int(text)))
    return out


def solved(tree: ET.ElementTree, doubts: Sequence) -> list[tuple[object, int]]:
    """(the open doubt of a rest whose count was not read, its length) for
    each the marks settle.  One part."""
    from . import missing_bars, rest_counts

    parts = tree.getroot().findall("part")
    if len(parts) != 1:
        return []
    measures = parts[0].findall("measure")
    seen = marks(parts[0])
    unread = {d.measure: d for d in doubts if d.kind == rest_counts.UNREAD and not d.resolved
              and d.measure is not None and 0 <= d.measure < len(measures)}
    lost = {d.measure for d in doubts if d.kind == missing_bars.KIND and not d.resolved
            and d.measure is not None}
    out = []
    for at, doubt in sorted(unread.items()):
        if not rest_counts._only_rest(measures[at]) or rest_counts._held(measures[at]) is not None:
            continue
        before = [(k, n) for k, n in seen if k <= at]
        stop = min((k for k in unread if k > at), default=len(measures))
        after = [(k, n) for k, n in seen if at < k < stop]
        off = {n - k - 1 for k, n in after}
        if any(n != k + 1 for k, n in before) or len(after) < AGREE or len(off) != 1:
            continue
        longer = off.pop()
        since = before[-1][0] if before else 0
        if longer < 1 or any(since <= k <= after[0][0] for k in lost):
            continue
        out.append((doubt, longer + 1))
    return out


def as_printed(tree: ET.ElementTree, doubts: Sequence) -> list[tuple[int, int, int]]:
    """Write those lengths in.  Returns (index of the measure the bars went
    before, how many, page) for each, as `drawn_bars.Written.put_in`; the
    doubt of each says what was done."""
    from . import dropped_bars, rest_counts

    found = solved(tree, doubts)
    if not found:
        return []
    part = tree.getroot().find("part")
    measures = part.findall("measure")
    fresh, put = set(), []
    for doubt, count in reversed(found):
        for bar in rest_counts._make(part, measures[doubt.measure], count):
            bar.attrib.pop("id", None)          # the first bar's own, where it has one
            fresh.add(id(bar))
        put.append((doubt.measure + 1, count - 1, doubt.page))
        doubt.resolved = RESOLVED
        doubt.detail = (f"a rest of {count} bars: the original prints a multi-bar rest here whose "
                        "number could not be read, and every boxed bar number after it stood "
                        f"{count - 1} too low; with {count} bars they are all right")
        doubt.suggestions = ["one bar of rest, as it was read"]
    now = part.findall("measure")
    dropped_bars._renumber(now, {k for k, m in enumerate(now) if id(m) in fresh})
    return sorted(put)
