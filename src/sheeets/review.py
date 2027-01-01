"""The order a piece's doubts are read in: one order over every kind.

A sidecar lists its doubts as they were found, and a doubt's place in that
list is what a review and an offer are kept by, so the list itself does not
move.  This says which to look at first.  It is an order and nothing else: no
doubt is left out, none is settled, no note changes.

Eight groups, in this order; within a group the bars the first engine was
least sure of come first, those with no confidence after, in bar order:

0. bars or a page the file lacks (`missing-bars`, `bar-count`, `page-failed`,
   and a multi-bar rest of another length on the page: every bar after one of
   these has the wrong number), and in a piece made for one player a bar where
   another reading has a note of theirs and this one a rest (`at_rest`,
   `server/sharing.py`): they would sit their own entry out;
1. a bar a drawn page contradicts (`confirm`): 98 of 101 such doubts on the
   engraved percussion set are on a bar that is wrong, where a bar the first
   engine read two ways is 101 of 140;
2. a bar the first engine read two ways;
3. any other open doubt on a bar;
4. any other open doubt: one that names no bar, or a line not checked;
5. a differing bar that one of the checker's own other readings holds as the
   file does;
6. a record of a change already made, or words, on a bar;
7. the same, naming no bar.

Measured against answer keys on 2026-11-13 (`NOTES.md`, "One review order
over every doubt"), on 100 real piano systems: wrong bars of the files (of
246) that some doubt has named once the first 10 / 25 / 50 % of each file's
doubts are read were 15 / 74 / 141 in the order shown before, and are 75 /
134 / 199; an order that knew the answers reaches 96 / 157 / 222.  On the
hundred the rules were first tuned on, 8 / 49 / 107 before and 72 / 122 / 168
(of 203; 91 / 148 / 187 knowing the answers).  The kind of a doubt on a bar
decides nothing, on purpose: putting the kinds with the best record first was
worse on both hundreds, because their bars are bars a differing-bar doubt has
already named.

Pure functions over the fields of a doubt, as an object or as the dictionary
a sidecar holds; a field a sidecar was written without is as good as None.
This module imports nothing of the readers so that anything may import it;
`tests/test_review.py` holds its names against theirs.
"""
from __future__ import annotations

from typing import Any, Mapping, Sequence

MISSING = frozenset({"missing-bars", "bar-count", "page-failed",
                     "rest-count-unread", "rest-count-differs"})
READ_TWO_WAYS = "second-reading-differs"
LINE = "not-checked"
WORDS = "text"

LACKING, DRAWING, TWO_WAYS, ON_A_BAR, WIDER, CHECKER_AGREES, RECORD, RECORD_NO_BAR = range(8)


def _field(doubt: Any, name: str) -> Any:
    return doubt.get(name) if isinstance(doubt, Mapping) else getattr(doubt, name, None)


def group(doubt: Any) -> int:
    """Which of the eight groups a doubt is read in."""
    kind, on_a_bar = _field(doubt, "kind"), _field(doubt, "measure") is not None
    if _field(doubt, "resolved") or kind == WORDS:
        return RECORD if on_a_bar else RECORD_NO_BAR
    if kind in MISSING or _field(doubt, "at_rest"):
        return LACKING
    if not on_a_bar or kind == LINE:
        return WIDER
    if _field(doubt, "drawing_differs"):
        return DRAWING
    if _field(doubt, "checker_agrees"):
        return CHECKER_AGREES
    if _field(doubt, "reread_differs") is True or kind == READ_TWO_WAYS:
        return TWO_WAYS
    return ON_A_BAR


def order(doubts: Sequence[Any]) -> list[int]:
    """Every doubt's index, the one to look at first first."""
    def key(index: int) -> tuple:
        doubt = doubts[index]
        sure, measure = _field(doubt, "confidence"), _field(doubt, "measure")
        return (group(doubt), sure is None, sure or 0.0,
                measure if measure is not None else -1, _field(doubt, "staff") or 0, index)
    return sorted(range(len(doubts)), key=key)


def numbered(report: dict) -> dict:
    """Give each doubt of a sidecar the number a person calls it by (`no`, 1
    first), in the order of `order`; in place, and the sidecar again.

    Kept from then on: a doubt that is answered, or taken, moves down the
    order and is still "doubt 5"."""
    listed = [d for d in report.get("doubts") or [] if isinstance(d, dict)]
    if any("no" not in doubt for doubt in listed):
        for at, index in enumerate(order(listed)):
            listed[index]["no"] = at + 1
    return report
