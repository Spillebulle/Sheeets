"""The editor's desk: a version with a list of edits made on it, and one page
of that drawn.

It stands in two places with the same code.  On the server it answers
`edit/preview` (`editing.py`).  On a device it runs in the app itself
(`app/src/desk/`, Python in the browser), because every press is a page drawn
again and a trip to the server and back for each was what made the editor slow
(2026-12-05).  So nothing here may know of a web server, a database or a
process: what it needs of a version it asks of a *shelf*, which has

    id              the version's
    source()        its file, as a tree
    spans()         which bars of it each page of the scan holds
    index(how)      where its pages and lines begin, drawn this way
    page(how, n)    page n (from 1) as it is drawn, or None where the shelf has none
    title()         what the library calls the piece
"""

from __future__ import annotations

import copy
import hashlib
import json
import re
import threading
from collections import OrderedDict
from xml.etree import ElementTree as ET

from .. import edits, front_matter
from . import one_page, viewer

_MEASURE_ID = re.compile(r'id="(m-\d+-\d+)"')


class Stopped(Exception):
    """An edit of the list that cannot be made: which, and why not."""

    def __init__(self, why: str, op: int) -> None:
        super().__init__(why)
        self.op = op


def copied(tree: ET.ElementTree) -> ET.ElementTree:
    """A deep copy, made a bar at a time: in one go nothing else on the
    server could run until it was done."""
    def bare(element: ET.Element) -> ET.Element:
        out = ET.Element(element.tag, dict(element.attrib))
        out.text, out.tail = element.text, element.tail
        return out
    root = bare(tree.getroot())
    for child in tree.getroot():
        if child.tag != "part":
            root.append(copy.deepcopy(child))
            continue
        part = bare(child)
        for measure in child:
            part.append(copy.deepcopy(measure))
        root.append(part)
    return ET.ElementTree(root)


def _own_copy(state: dict) -> ET.ElementTree:
    """A copy of a state's file to change: the one made ahead, if it is there."""
    return state.pop("spare", None) or copied(state["tree"])


def copy_ahead(state: dict) -> None:
    """Have a copy of a state's file ready, while nobody waits.

    An edit is made on a copy, so that the state before it can be undone to.
    Copying 600 bars took 150 ms of a press on a fast machine and 350 ms on the
    server (2026-12-05); between two presses there is time for it."""
    if "spare" not in state:
        state["spare"] = copied(state["tree"])


def flagged(state: dict) -> list[dict]:
    """The bars of a state that do not add up, counted once."""
    if "flags" not in state:
        state["flags"] = edits.flags(state["tree"])
    return state["flags"]


class Desk:
    """The last few lists of edits replayed, so that one more edit, or one
    undone, does not replay the whole list and lay the score out again."""

    def __init__(self, keep: int = 24) -> None:
        self.keep = keep
        self.held: OrderedDict[str, dict] = OrderedDict()
        self.lock = threading.Lock()
        self.bars: dict = {}            # `edits.model`'s

    @staticmethod
    def keys(version_id: str, ops: list[dict]) -> list[str]:
        """What the version is kept under with none of the edits, with the
        first, with the first two, and so on."""
        so_far = hashlib.sha256(version_id.encode())
        out = [so_far.hexdigest()]
        for op in ops:
            so_far.update(b"\x1f" + json.dumps(op, sort_keys=True).encode())
            out.append(so_far.hexdigest())
        return out

    def get(self, key: str) -> dict | None:
        with self.lock:
            found = self.held.get(key)
            if found is not None:
                self.held.move_to_end(key)
            return found

    def put(self, key: str, value: dict) -> dict:
        with self.lock:
            self.held[key] = value
            while len(self.held) > self.keep:
                self.held.popitem(last=False)
        return value

    def kept(self, version_id: str, ops: list[dict]) -> dict | None:
        return self.get(self.keys(version_id, ops)[-1])

    def renamed(self, state: dict, version_id: str) -> dict:
        """A version with its edits, saved: it lies here as the new version,
        at the page it was on, without the whole piece being drawn first."""
        tree = edits.finish(copied(state["tree"]))
        fresh = {"tree": edits.begin(tree), "origin": tree, "said": [], "select": []}
        if "spans" in state:
            fresh["spans"] = edits.spans(state["spans"], state["tree"]) if state["spans"] else []
        if "views" in state:
            # (no page is "as it was": the new version has not been drawn)
            fresh["views"] = {how: {**view, "was": []} for how, view in state["views"].items()}
        return self.put(self.keys(version_id, [])[0], fresh)

    def replay(self, shelf, ops: list[dict]) -> dict:
        """The version with `ops` applied: {"tree" (marked), "said", "select"}.
        Raises `Stopped` at the operation that was refused."""
        keys = self.keys(shelf.id, ops)
        start, state = 0, None
        for start in range(len(ops), -1, -1):   # the longest run of them kept: one press may be several
            state = self.get(keys[start])
            if state is not None:
                break
        if state is not None and start == len(ops):
            return state
        if state is None:
            tree = edits.begin(shelf.source())
            state = {"tree": tree, "origin": tree, "said": [], "select": []}
            if ops:
                self.put(keys[0], state)
        tree = _own_copy(state) if ops[start:] else state["tree"]
        said, select = list(state["said"]), list(state["select"])
        for at in range(start, len(ops)):
            try:
                done = edits.apply(tree, ops[at])
            except edits.Refused as refused:
                raise Stopped(str(refused), at) from None
            said.append(done.said)
            select = done.select
        made = {"tree": tree, "origin": state["origin"], "said": said, "select": select}
        if "spans" in state:
            made["spans"] = state["spans"]
        if "views" in state:
            was, now = edits.origins(state["tree"]), edits.origins(tree)
            made["views"] = {how: {"starts": one_page.moved(view["starts"], was, now), "pages": {},
                                   "lines": one_page.moved(view["lines"], was, now), "was": view["was"]}
                             for how, view in state["views"].items()}
        return self.put(keys[-1], made)

    def laid_out(self, shelf, state: dict, how: viewer.Print) -> dict:
        """Where the pages of the edited file begin, drawn this way, and the
        pages of it drawn so far."""
        views = state.setdefault("views", {})
        if how not in views:
            index = shelf.index(how)
            starts, lines, seen = {}, [], None
            for page, bar, _staff, left, _right, _top, _bottom in index["boxes"]:
                starts.setdefault(page, bar)
                if bar not in lines and (seen is None or page != seen[0] or left < seen[1] - 1e-6):
                    lines.append(bar)
                seen = (page, left)
            was, now = list(range(len(index["numbers"]))), edits.origins(state["tree"])
            first = sorted(starts.values()) or [0]
            views[how] = {"starts": one_page.moved(first, was, now), "pages": {},
                          "lines": one_page.moved(lines, was, now), "was": first}
        return views[how]

    def drawn(self, shelf, state: dict, how: viewer.Print, page: int, measure: int | None
              ) -> tuple[int, str]:
        """The page asked for, or the one a bar is on: its number from 0 and
        the drawing.  Only that page is drawn (`one_page`)."""
        tree = state["tree"]
        if not edits.origins(tree):
            return 0, ""
        view = self.laid_out(shelf, state, how)
        while True:
            starts = view["starts"]
            at = min(max(page if measure is None else one_page.page_of(starts, measure), 0),
                     len(starts) - 1)
            first = starts[at]
            if first not in view["pages"]:
                bars = len(edits.origins(tree))
                end = starts[at + 1] if at + 1 < len(starts) else bars
                before = [*view["was"], len(edits.origins(state["origin"]))]
                if (first, end) in zip(before, before[1:]) and one_page.same(
                        tree, state["origin"], first, end):
                    as_was = shelf.page(how, before.index(first) + 1)
                    if as_was is not None:
                        view["pages"][first] = as_was
                        continue
                # A bar being written into holds one note at first, and
                # Verovio draws it as narrow as that note: too narrow to
                # tap the next one in beside it.  The widest minimum
                # Verovio allows, and only while there is such a bar.
                short = any(first <= f["measure"] < end and f["edited"]
                            for f in flagged(state))
                view["pages"][first], view["starts"] = how.page(
                    tree, shelf.title(), starts, at, view["lines"],
                    {"measureMinWidth": 30} if short else None)
            # A page that holds less than it was thought to hands its last
            # bars on, and the bar wanted may be one of them.
            if measure is None or one_page.page_of(view["starts"], measure) == at:
                return at, view["pages"][first]

    def preview(self, shelf, ops: list[dict], page: int | None = None, focus: dict | None = None,
                view: dict[str, str] | None = None) -> dict:
        """The version with a list of edits applied: one page of it drawn, the
        bars on that page as the editor needs them, and every bar that does
        not add up.

        `page` from 1, or `focus`, {"part", "measure"}: the page with that bar.
        With neither, the page with what the last edit wrote.  `view` is how
        it is drawn (`viewer.Print.of`).  Raises `Stopped` for an edit that
        cannot be made, LookupError or ValueError for a page that cannot."""
        state = self.replay(shelf, ops)
        select, tree = state["select"], state["tree"]
        parts = [p.get("id") for p in tree.getroot().findall("part")]
        measure = focus["measure"] if focus is not None and page is None else None
        if focus is None and page is None and select:
            measure = select[0][1]
        elif focus is None and page is None and ops and parts:
            # An edit that leaves no note to select (a text, a time, a bar
            # taken out) is still at a bar, and that bar's page is the one
            # to show: without this every such press went back to page 1.
            at = ops[-1].get("to", ops[-1].get("measure"))
            if isinstance(at, int):
                measure = min(max(at, 0), len(edits.origins(tree)) - 1)
        try:
            how = viewer.Print.of(**{"profile": "page", **(view or {})})
        except TypeError:
            raise ValueError("A page cannot be drawn that way.") from None
        at, svg = self.drawn(shelf, state, how, (page or 1) - 1, measure)
        # Verovio draws the parts' bars as one measure carrying the first
        # part's id; the bars of every part at those places are sent.
        places = {int(found.split("-")[2]) for found in _MEASURE_ID.findall(svg)}
        bars = edits.model(tree, {edits.measure_id(p, m) for p in range(len(parts)) for m in places},
                           self.bars)
        if "whole" not in state:
            state["whole"] = self.whole(shelf, state, parts)
        if len(self.bars) > 4000:
            self.bars.clear()
        starts = state["views"][how]["starts"] if svg else []
        return {
            **state["whole"], "pages": len(starts), "page": at + 1, "svg": svg, "bars": bars,
            # the first bar after the page
            "through": [*starts, state["whole"]["measures"]][at + 1] if svg else 0,
            "said": state["said"],
            "select": [edits.note_id(parts.index(p), m, n) for p, m, n in select if p in parts],
        }

    def whole(self, shelf, state: dict, parts: list[str]) -> dict:
        """What the editor is told of the whole file, whichever page it shows."""
        tree = state["tree"]
        root, counted = tree.getroot(), edits.origins(tree)
        if "spans" not in state:
            state["spans"] = shelf.spans()
        spans = edits.spans(state["spans"], tree) if state["spans"] else []

        def called(tag: str) -> list[str]:
            return [(root.findtext(f"part-list//score-part[@id='{p}']/{tag}") or "").strip() for p in parts]
        scanned: list[int | None] = [None] * len(counted) if spans else []
        for span in reversed(spans):        # the first that holds a bar has it
            for k in range(max(span["first_measure"], 0),
                           min(span["first_measure"] + span["measures"], len(counted))):
                scanned[k] = span.get("page")
        return {"measures": len(counted), "parts": parts, "origins": counted,
                "names": called("part-name"), "shorts": called("part-abbreviation"),
                "numbers": [m.get("number") for m in root.find("part").findall("measure")]
                if parts else [],
                "flags": flagged(state),
                # the piece's details and its movements as the edits leave them
                "front": front_matter.describe(tree), "scan_pages": scanned}
