"""What a doubt offers that a person can take, and the taking of it.

One place for both, because two routes need them to say the same thing: the
`take` route, which makes the new version, and the choices a doubt is shown
with (`choices.py`), which draw the bar *as it would be* beside the bar as it
is.  A drawing made by anything but the function that does the taking could
show a person one bar and write another.
"""

from __future__ import annotations

import re
from types import SimpleNamespace
from xml.etree import ElementTree as ET

from .. import decisions, dropped_bars, instrument_doubts, repeat_signs

# The second engine's reading, kept beside a version so that a person can take
# its version of a bar the engines read differently.
SECOND_READING = "second.musicxml"
# The first engine's own second reading, as it was held against the file: kept
# for the bars it read two ways.
OWN_SECOND_READING = "again.musicxml"
# What the first engine saw on each page (its reading, with the boxes of what
# it detected), kept so that a bar's rhythm can be read from it again when a
# person takes that offer: {"<page>": reading}, as `rhythm.load` returns them.
PAGE_READINGS = "page-readings.json"

# What a person can take, and the file kept beside the version that it needs.
OFFERS = {"second-engine-bar": SECOND_READING, "second-reading-bar": OWN_SECOND_READING,
          "rhythm-as-printed": PAGE_READINGS,
          "take-bar-out": None, "put-bar-in": SECOND_READING, "repeat-previous-bar": None,
          # not taken as it is: a person says which instrument (`take`'s body)
          "instrument": None}
_REPEAT = re.compile(r"^repeat the previous bar \(bar (\S+)\)")

# What the person chose, for the doubt's record and for the version's.
SAID = {"second-engine-bar": ("the second engine's reading", "the second engine's bar"),
        "second-reading-bar": ("the other reading of this bar", "the other reading of a bar"),
        "rhythm-as-printed": ("the rhythm the original spells", "the rhythm as printed"),
        "take-bar-out": ("to take this bar out again", "a bar taken out again"),
        "put-bar-in": ("to put in the bar the second engine read", "a bar put in"),
        "repeat-previous-bar": ("to repeat the bar before", "the bar before again"),
        "instrument": ("which instrument it is", "which instrument a text means")}


def takeable(doubt: dict) -> bool:
    """A doubt about one bar the two engines read differently, where the
    second engine has a version of it: that version is its suggestion, and a
    doubt with none ("the reading at audiveris has no bar here at all") has
    nothing to take."""
    return (doubt.get("kind") == "engines-differ" and doubt.get("measure") is not None
            and bool(doubt.get("part")) and bool(doubt.get("suggestions"))
            and not doubt.get("resolved"))   # settled by the ingest, or taken already


def offered(doubt: dict) -> str | None:
    """Which of `OFFERS` a doubt's candidate is, from the doubt alone; None
    where it has nothing a person can take, or it has been taken."""
    if takeable(doubt):
        return "second-engine-bar"
    if doubt.get("measure") is None or not doubt.get("part"):
        return None
    if doubt.get("kind") == "second-reading-differs":
        return "second-reading-bar" if doubt.get("suggestions") and not doubt.get("resolved") else None
    if dropped_bars.still_put_in(doubt):
        return "take-bar-out"
    if doubt.get("resolved"):
        return None
    if doubt.get("kind") == instrument_doubts.KIND and doubt.get("text"):
        return "instrument"
    if doubt.get("kind") == "rhythm-as-printed" and doubt.get("suggestions"):
        return "rhythm-as-printed"
    if dropped_bars.offer(doubt):
        return "put-bar-in"
    if doubt.get("kind") == repeat_signs.UNREAD and _repeated(doubt):
        return "repeat-previous-bar"
    return None


def _repeated(doubt: dict) -> str | None:
    """The number of the bar an unread sign's doubt offers to repeat."""
    found = next((m for m in map(_REPEAT.match, doubt.get("suggestions") or []) if m), None)
    return found.group(1) if found else None


def apply(action: str, tree: ET.ElementTree, doubts: list[dict], index: int, pages: list,
          second: ET.ElementTree | None = None, seen: dict | None = None,
          paired: tuple | None = None, instrument: str | None = None) -> tuple[str, tuple[int, int] | None]:
    """Do what `doubts[index]` offers to `tree`, in place.

    `second` is the reading the offer takes its bar from (the second engine's,
    or the first engine's own other one) and `seen` what the first engine
    saw on each page, for the offers that need them (`OFFERS`); `pages` is the
    sidecar's list of which bars are on which page.  Returns a sentence saying
    what was done and, where a bar went in or came out, (its measure index,
    how many bars: negative for out) -- `doubts` then follows its bars, in
    place.  Raises `decisions.Refused`, nothing changed, where the file is no
    longer as the doubt found it.  `paired` is `decisions.pairing(tree,
    second)` where the caller has it (it does not depend on the bar).
    """
    doubt = doubts[index]
    part, measure = doubt["part"], int(doubt["measure"])
    if action in ("second-engine-bar", "second-reading-bar"):
        decisions.bar_of(tree, part, measure, doubt.get("number"))
        return decisions.take_bar(tree, second, part, measure, paired), None
    if action == "rhythm-as-printed":
        from .. import rhythm

        decisions.bar_of(tree, part, measure, doubt.get("number"))
        # Only the page the bar is on is read again: every bar of a page is
        # laid out afresh to find the one, and a long piece has many pages.
        spans = [SimpleNamespace(**span) for span in pages]
        here = [s for s in spans if isinstance(getattr(s, "first_measure", None), int)
                and isinstance(getattr(s, "measures", None), int)
                and s.first_measure <= measure < s.first_measure + s.measures]
        return rhythm.take(
            tree, here or spans,
            {int(page): reading for page, reading in (seen or {}).items()},
            part, measure, doubt.get("staff")), None
    if action == "take-bar-out":
        said, at, by = dropped_bars.take_out(tree, doubts, index)
        return said, (at, by)
    if action == "put-bar-in":
        said, at, by = dropped_bars.put_in_chosen(tree, second, doubts, index)
        return said, (at, by)
    if action == "repeat-previous-bar":
        decisions.bar_of(tree, part, measure, doubt.get("number"))
        return repeat_signs.repeat_previous(tree, part, measure, _repeated(doubt)), None
    if action == "instrument":
        if not instrument:
            raise decisions.Refused("Say which instrument it is.")
        return instrument_doubts.choose(tree, doubt, instrument, doubts), None
    raise decisions.Refused("This doubt offers nothing that can be taken.")
