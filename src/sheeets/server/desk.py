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

from .. import breaks, edits, front_matter, page_spans, papers, passages, signs
from . import one_page, paper_desk, standing, viewer

_MEASURE_ID = re.compile(r'id="(m-\d+-\d+)"')

# Edits that change notes inside the bars they name and nothing the other
# bars are read by.  After one of these the editor is told only the bars it
# changed, at once, and the page is drawn behind (`Desk.quick`, 2026-12-05):
# drawing was 110 to 180 ms of every press on a device.  Whether the other
# bars really are read as before is checked each time (`_frame_of`), not
# trusted to the list.
QUICK = frozenset({"pitch", "move", "duration", "rest", "note", "head", "cue", "tie", "tuplet", "tremolo",
                   "accidental", "insert", "delete", "fermata", "write", "length", "divide", "clear",
                   "grace", "mark", "sticking", "beam", "bracket"})


# Edits whose line can be drawn before their page (`Desk.line`): those that
# change what stands in the bars they name.
LINED = QUICK | {"slur", "line", "trill-line", "dynamic", "lyric", "chord-symbol", "sign", "text", "transpose"}

# How many presses `Desk.line` makes on the line alone before it makes them on
# the piece instead.
LINE_OPS = 8
# Bars taken along on each side of the line.
LINE_ROUND = 8


# Edits after which the lines are laid out again from the file as it now is,
# where the editor otherwise keeps the lines of the page it opened (`laid_out`).
# Bars pasted over a multi-bar rest, or a rest written as single bars, were
# drawn on the one line the rest had stood on: 13 bars where there had been 6
# (the owner, 2026-12-12: "If I paste over a multibar rest it has to fit all
# that into a single bar").  Not at a save: the page would move under the pen
# every few seconds of writing.  Not where rests are joined: their lines are
# kept apart on purpose (`breaks`, `test_rests_joined_in_the_editor_leave_its_lines_apart`).
# And `relayout`, Edit's "Lay out lines again", for everything else.
def relays(op: dict) -> bool:
    """Whether an edit has the lines laid out again (above)."""
    return op.get("op") in ("paste", "relayout") or (op.get("op") == "multi-rest" and (
        op.get("on", True) is False or "open" in op))


class Stopped(Exception):
    """An edit of the list that cannot be made: which, and why not."""

    def __init__(self, why: str, op: int) -> None:
        super().__init__(why)
        self.op = op


def copied(tree: ET.ElementTree) -> ET.ElementTree:
    """A deep copy, made a bar at a time: in one go nothing else on the
    server could run until it was done.

    Each bar by `copy.deepcopy`, which for an element is the C accelerator's
    own copy.  A copy written in Python was used from 2026-12-05 (a deepcopy
    of the whole tree had measured slower in the browser then); on the
    1,313-bar stress part, bar by bar, it took 78 to 92 ms in Pyodide 3.14 and
    47 ms in CPython where `copy.deepcopy` takes 22 to 24 and 21 (2026-12-11).
    The first write after an undo copies the whole part while the page waits
    (the undo is answered by the app and its state's spare was taken): half
    of why every other write of the measuring run was slow."""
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
        part.extend([copy.deepcopy(measure) for measure in child])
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


def shared(state: dict, before: dict | None) -> None:
    """Let the file of a state hold the very bars of the state it was made
    from where no edit touched them, so that a state kept to be undone to is
    the bars its edits changed and not a file (6 MB each on the stress part,
    twelve a worker, and a wasm memory never shrinks, 2026-12-22).

    A state's file is not changed once the state is made: an edit is made on
    a copy of every bar (`copied`), a save marks a copy (`_kept_as`)."""
    changed = state.get("quick")
    if before is None or changed is None or state.get("shared"):
        return
    state["shared"] = True
    changed = set(changed)
    for part, was in zip(state["tree"].getroot().findall("part"), before["tree"].getroot().findall("part")):
        name, bars, old = part.get("id"), part.findall("measure"), was.findall("measure")
        if was.get("id") == name and len(bars) == len(part) == len(old) == len(was):
            part[:] = [bar if (name, k) in changed else kept for k, (bar, kept) in enumerate(zip(bars, old))]


def _kept_as(tree: ET.ElementTree) -> ET.ElementTree:
    """`edits.begin(edits.finish(copied(tree)))` with only the bars copied
    whose marks a saved version has otherwise: those edited since the last
    save and those that moved.  The rest are the same bars."""
    def bare(element: ET.Element) -> ET.Element:
        out = ET.Element(element.tag, dict(element.attrib))
        out.text, out.tail = element.text, element.tail
        return out
    root = bare(tree.getroot())
    root.attrib.pop(edits.APART, None)
    for child in tree.getroot():
        if child.tag != "part":
            root.append(copy.deepcopy(child))
            continue
        part, at = bare(child), -1
        for bar in child:
            if bar.tag == "measure":
                at += 1
                if _marked_otherwise(bar, at):
                    bar = copy.deepcopy(bar)
                    _mark(bar, at)
            else:
                bar = copy.deepcopy(bar)
            part.append(bar)
        root.append(part)
    return ET.ElementTree(root)


def counted(state: dict, key: str = "tree") -> list[int | None]:
    """`edits.origins` of a state's file (or of its `origin`), counted once:
    a state's file is not changed after the state is made, and a press asked
    for it eight times (2.5 ms each in Pyodide on the stress part)."""
    held = state.setdefault("counted", {})
    if key not in held:
        held[key] = edits.origins(state[key])
    return held[key]


def _mover(tree: ET.ElementTree, was: list, now: list, before: ET.ElementTree | None = None):
    """Where lines and pages begin after the edits that made `tree`, from where
    they began before them (`before`: the file then; else the version's own)."""
    still = edits.stillest(tree)
    if still is None:
        return lambda starts: one_page.moved(starts, was, now)
    old, new = was if before is None else edits.origins(before, still), edits.origins(tree, still)
    return lambda starts: one_page.followed(starts, old, new)


def flagged(state: dict) -> list[dict]:
    """The bars of a state that do not add up, counted once.  After a quick
    edit only the bars it changed are counted again."""
    if "flags" not in state:
        before = state.pop("flags_before", None)
        if before is not None and state.get("quick") is not None:
            state["flags"] = _flags_again(state["tree"], before, state["quick"])
        else:
            state["flags"] = edits.flags(state["tree"])
    return state["flags"]


def _flags_again(tree: ET.ElementTree, before: list[dict], changed: list[tuple[str, int]]) -> list[dict]:
    """`edits.flags` of a file whose bars are the same as when `before` was
    counted, but for `changed`; in the same order."""
    parts = edits._parts(tree)
    order = {part.get("id"): k for k, part in enumerate(parts)}
    gone = set(changed)
    out = [f for f in before if (f["part"], f["measure"]) not in gone]
    for part_id in {p for p, _m in changed}:
        part = parts[order[part_id]]
        measures, every = part.findall("measure"), edits.frames(part)
        for p, index in changed:
            if p != part_id or not 0 <= index < len(measures):
                continue
            measure = measures[index]
            state = edits.bar_state(measure, every[index])
            if not state["adds_up"]:
                out.append({"part": part_id, "measure": index, "number": measure.get("number"),
                            "expected": str(state["expected"]), "length": str(state["length"]),
                            "edited": measure.get(edits.EDITED) is not None})
    return sorted(out, key=lambda f: (order[f["part"]], f["measure"]))


# What reaches from one bar into another: an edit that takes away or puts in
# one end of these may change the bar at the other end.
_REACHING = frozenset({"tie", "tied", "slur", "wedge", "octave-shift", "dashes", "bracket", "pedal",
                       "glissando", "slide", "wavy-line"})


def _bar_context(measure: ET.Element) -> tuple:
    """What of one bar the other bars are read by: what it states (clef, key,
    time, a multi-bar rest) and the ends of whatever reaches over a barline."""
    return (tuple(ET.tostring(a) for a in measure.findall("attributes")),
            tuple((node.tag, node.get("type"), node.get("number")) for node in measure.iter()
                  if node.tag in _REACHING))


def _reaching(part: ET.Element) -> tuple:
    """Every end of whatever reaches over a barline, in the whole part.  An
    edit may tidy one away in a bar it does not name: a tie to nothing at the
    end of the piece went when a rest was written two bars before it.  In
    one walk of the part, not one a kind (16 ms against 10 in Pyodide on the
    stress part, every press)."""
    found: dict[str, list] = {tag: [] for tag in _REACHING}
    for node in [node for node in part.iter() if node.tag in _REACHING]:
        found[node.tag].append((node.get("type"), node.get("number")))
    return tuple(tuple(found[tag]) for tag in sorted(_REACHING))


def _voices(measure: ET.Element) -> set:
    return {edits._voice(note) for note in measure.iter("note")}


def _part_context(state: dict, part_id: str) -> dict:
    """Of a state's part, counted once and handed on to the states quick
    edits make of it: which voice is which, and the bars inside multi-bar
    rests (`edits.model` reads both)."""
    held = state.setdefault("context", {})
    if part_id not in held:
        part = edits._part(state["tree"], part_id)
        joined = dict(signs.rests_joined(part))
        held[part_id] = {"layers": passages.layers(part), "reaching": _reaching(part), "joined": joined,
                         "resting": {k + n for k, count in joined.items() for n in range(count)}}
    return held[part_id]


def _starts(index: dict) -> list[int]:
    """The bars the pages of a drawing begin with, from its index."""
    starts: dict[int, int] = {}
    for page, bar, *_rest in index["boxes"]:
        starts.setdefault(page, bar)
    return sorted(starts.values()) or [0]


def _lines(index: dict) -> list[int]:
    """The bars the lines of a drawing begin with, from its index."""
    lines, seen = [], None
    for page, bar, _staff, left, _right, _top, _bottom in index["boxes"]:
        if bar not in lines and (seen is None or page != seen[0] or left < seen[1] - 1e-6):
            lines.append(bar)
        seen = (page, left)
    return lines


def _marked_anew(tree: ET.ElementTree) -> ET.ElementTree:
    """`edits.begin(edits.finish(tree))` where the tree lies, with no copy:
    the marks of a saved version, each bar's attributes in the same order.
    Only the bars marked otherwise are written to, and nothing in a bar is
    gone through (70,000 elements on the stress part)."""
    tree.getroot().attrib.pop(edits.APART, None)
    for part in tree.getroot().findall("part"):
        for at, bar in enumerate(part.findall("measure")):
            if _marked_otherwise(bar, at):
                _mark(bar, at)
    return tree


def _marked_otherwise(bar: ET.Element, at: int) -> bool:
    return bar.get(edits.WAS) != str(at) or bar.get(edits.EDITED) is not None or bar.get(edits.UNSURE) is not None


def _mark(bar: ET.Element, at: int) -> None:
    for mark in (edits.WAS, edits.EDITED, edits.UNSURE):
        bar.attrib.pop(mark, None)
    bar.set(edits.WAS, str(at))


def _carried(state: dict) -> dict:
    """What a saved version's state is told by the state it was saved from:
    what is read off the music and not off the marks.  Which voice is which
    and the ends that reach over a barline (`context`), and the bars that do
    not add up, now none of them written into since the save.  Counted again,
    and the file copied again, they made the first press after a save 72 ms
    against 43 for its `quick` in node Pyodide on the stress part (42 now);
    `tests/test_desk_saved.py` holds them against a full count."""
    out: dict = {}
    if "context" in state:
        out["context"] = dict(state["context"])
    if "flags" in state or (state.get("flags_before") is not None and state.get("quick") is not None):
        out["flags"] = [{**flag, "edited": False} for flag in flagged(state)]
    out.update({key: dict(state[key]) for key in ("alone", "across") if key in state})
    return out


def _one_line(tree: ET.ElementTree, first: int, end: int) -> bool:
    """Whether a staff has one line in every one of these bars."""
    if next(tree.getroot().iter("staff-lines"), None) is None:
        return False
    return any(all(frame.lines.get(staff, 5) == 1 for frame in told)
               for part in tree.getroot().findall("part") if (told := edits.frames(part)[first:end])
               for staff in range(1, told[0].staves + 1))


def _key_on_drums(tree: ET.ElementTree, first: int, end: int) -> bool:
    """Whether the key changes in these bars, after the first, with a percussion
    clef in the score: the engraver then prints the key on that staff too on
    the page's lines from there on, and on no line of a page that begins under
    it."""
    parts = tree.getroot().findall("part")
    if not any(sign.text == "percussion" for part in parts for sign in part.iter("sign")):
        return False
    return any(held.find("key") is not None for part in parts
               for m in part.findall("measure")[first + 1:end] for held in m.findall("attributes"))


def _mixed(tree: ET.ElementTree, first: int, end: int) -> bool:
    """Whether a staff has one line in some of these bars and more in others
    (`render._five_for_one`, which asks it of the page it is given)."""
    if next(tree.getroot().iter("staff-lines"), None) is None:
        return False
    for part in tree.getroot().findall("part"):
        told = edits.frames(part)[first:end + one_page._MORE]
        for staff in range(1, told[0].staves + 1 if told else 1):
            lines = {frame.lines.get(staff, 5) for frame in told}
            if 1 in lines and len(lines) > 1:
                return True
    return False


def _alike(a: ET.Element, b: ET.Element) -> bool:
    """Whether two bars are the same but for the editor's marks on them."""
    marks = (edits.WAS, edits.EDITED)
    x, y = list(a.iter()), list(b.iter())
    return len(x) == len(y) and all(
        m.tag == n.tag and (m.text or "").strip() == (n.text or "").strip() and len(m) == len(n) and m.attrib == n.attrib
        for m, n in zip(x[1:], y[1:])) and {k: v for k, v in a.items() if k not in marks} == {k: v for k, v in b.items() if k not in marks}


def _repeated(tree: ET.ElementTree, first: int, end: int) -> bool:
    """Whether a sign that repeats bars stands in or over any of these."""
    if next(tree.getroot().iter("measure-repeat"), None) is None:
        return False
    for part in tree.getroot().findall("part"):
        over = False
        for k, measure in enumerate(part.findall("measure")[:end]):
            here = [sign.get("type") for sign in measure.iter("measure-repeat")]
            if k >= first and (over or here):
                return True
            over = here[-1] == "start" if here else over
    return False


def _loose_tie(tree: ET.ElementTree, first: int, end: int) -> bool:
    """Whether a tie begun in these bars is not taken up by the next note of
    its pitch, sharp or flat as it is (one end made flat, 2026-12-22): the engraver then ties it to a note far on, or to none, by
    what else is on the page."""
    for part in tree.getroot().findall("part"):
        bars, begun = part.findall("measure"), {}
        for m in range(first, min(end + 1, len(bars))):
            for note in bars[m].findall("note"):
                kinds = {t.get("type") for t in note.findall("tie")} | {t.get("type") for t in note.iter("tied")}
                pitch = tuple(node.text for name in ("pitch", "unpitched") for node in note.findall(f"{name}/*") if node.tag != "alter")
                alter = float(note.findtext("pitch/alter") or 0)
                if pitch in begun and ("stop" not in kinds or begun[pitch][1] != alter):
                    return True
                begun.pop(pitch, None)
                if "start" in kinds and m < end:
                    begun[pitch] = m, alter
        if any(m < end - 1 for m, _alter in begun.values()):
            return True
    return False


def _clefs(tree: ET.ElementTree) -> dict[tuple[int, int], tuple[int, int]]:
    """How many clefs each bar that has any says, and how many of them are drawn
    (`viewer.clefs_where_seen`), which goes by the notes far after a clef."""
    if not any(note.find("clef") is not None for note in tree.getroot().iter("attributes")):
        return {}

    def held(one: ET.ElementTree) -> dict[tuple[int, int], int]:
        return {(p, m): n for p, part in enumerate(one.getroot().findall("part")) for m, measure in enumerate(part.findall("measure"))
                if (n := sum(len(a.findall("clef")) for a in measure.findall("attributes")))}
    seen = held(viewer.clefs_where_seen(tree))
    return {where: (n, seen.get(where, 0)) for where, n in held(tree).items()}


def _clefs_alone(tree: ET.ElementTree, clefs: dict, first: int, end: int) -> bool:
    """Whether the clefs of the line `first` to `end`, and the one its end tells
    of, are drawn where only its own bars are looked at as they are in the piece."""
    if not any(first <= m <= end for _p, m in clefs):
        return True
    if any(m == first and first and seen < said for (_p, m), (said, seen) in clefs.items()):
        return False
    alone = _clefs(one_page.excerpt(tree, first, end + 1))
    return all(alone.get((p, m - first)) == told for (p, m), told in clefs.items() if first < m <= end)


def _wide(widths: dict[int, tuple[int, int]], bar: int) -> int:
    return widths[bar][1] - widths[bar][0]


def _further(bar: dict, by: int, over: int = 0) -> dict:
    """A bar as the editor needs it, told of an excerpt, as the bar `by`
    further on that it is in the piece, and of a part with `over` others
    before it in the file."""
    p, measure = bar["p"] + over, bar["measure"] + by
    here, there = f"{edits.measure_id(bar['p'], bar['measure'])}:", f"{edits.measure_id(p, measure)}:"

    def group(name: str | None) -> str | None:      # a beam's, named after its bar
        return there + name[len(here):] if name and name.startswith(here) else name
    return {**bar, "id": edits.measure_id(p, measure), "p": p, "measure": measure,
            "events": [{**ev, "id": edits.note_id(p, measure, ev["i"]), "beam": group(ev["beam"])}
                       for ev in bar["events"]],
            **({"dashed": [{**d, "from": d["from"] + by, "to": None if d["to"] is None else d["to"] + by}
                           for d in bar["dashed"]]} if bar.get("dashed") else {})}


class Desk:
    """The last few lists of edits replayed, so that one more edit, or one
    undone, does not replay the whole list and lay the score out again."""

    def __init__(self, keep: int = 24, above: bool = True) -> None:
        self.keep = keep
        # Of a file whose parts are printed each on its own paper, the pages are those of each paper's own desk.
        self.papers = paper_desk.PaperDesk(self) if above else None
        self.held: OrderedDict[str, dict] = OrderedDict()
        self.base = ""                  # the version put last, with none of its edits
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
            # Never the version all its edits are counted from: an undo back past what is kept is
            # replayed from it, and without it the file was written out, read and marked first
            # (1.2 s in node's Pyodide on the stress part, 2026-12-22).
            while len(self.held) > self.keep:
                del self.held[next(k for k in self.held if k != self.base or len(self.held) == 1)]
        return value

    def kept(self, version_id: str, ops: list[dict]) -> dict | None:
        return self.get(self.keys(version_id, ops)[-1])

    def several(self, state: dict) -> list[papers.Paper]:
        """The papers of a state's file; none where it is a part or a score like any other."""
        if self.papers is None:
            return []
        if "papers" not in state:
            state["papers"] = papers.groups(state["tree"])
        return state["papers"]

    def renamed(self, state: dict, version_id: str, own: bool = False, was: str = "", ops: list[dict] = ()) -> dict:
        """A version with its edits, saved: it lies here as the new version,
        at the page it was on, without the whole piece being drawn first.

        `own`: the new version's file holds the state's own bars, but for
        those with other marks (`_kept_as`), and the state's copy made ahead
        goes to it, marked again where it lies.  Only where nothing else can
        be using the state (a device's worker, one call at a time): on the
        stress part a save copied the file twice and wrote it out, 185 ms a
        worker in node Pyodide, 1.0-1.6 s on the owner's tablet, and the press
        after it copied it again (2026-12-11).  What does not change with the
        marks goes over too (`_carried`).

        `was` and `ops`: the version it was made from and its edits, which the
        desks of its papers need to be told (`paper_desk`)."""
        if was and self.several(state):
            self.papers.renamed(state, was, list(ops), version_id, own)
        fresh = {"said": [], "select": [], "resaved": True, **_carried(state)}
        if "spans" in state:
            fresh["spans"] = edits.spans(state["spans"], state["tree"]) if state["spans"] else []
        if own:
            shared(state, self.get(state.get("parent", "")))
            tree = _kept_as(state["tree"])
            spare = state.pop("spare", None)
            if spare is not None:
                fresh["spare"] = _marked_anew(spare)
        else:
            tree = edits.begin(edits.finish(copied(state["tree"])))
        fresh["tree"] = fresh["origin"] = tree
        if state.get("fresh"):
            fresh["fresh"] = True
        if "views" in state:
            # (no page is "as it was": the new version has not been drawn)
            fresh["views"] = {how: {**view, "was": []} for how, view in state["views"].items()}
        self.base = self.keys(version_id, [])[0]
        return self.put(self.base, fresh)

    def ready(self, version_id: str, ops: list[dict]) -> None:
        """Have the copy the next edit is made on, while nobody waits."""
        state = self.kept(version_id, ops)
        if state is None:
            return
        for other in self.held.values():        # one copy made ahead, not one for each state undone to
            if other is not state:
                other.pop("spare", None)
        shared(state, self.get(state.get("parent", "")))
        copy_ahead(state)
        if self.several(state):
            self.papers.ready(state, version_id, ops)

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
            self.base = keys[0]
            if ops:
                self.put(keys[0], state)
        tree = _own_copy(state) if ops[start:] else state["tree"]
        said, select, changed = list(state["said"]), list(state["select"]), set()
        for at in range(start, len(ops)):
            try:
                done = edits.apply(tree, ops[at])
            except edits.Refused as refused:
                raise Stopped(str(refused), at) from None
            said.append(done.said)
            select = done.select
            changed.update(done.bars)
        made = {"tree": tree, "origin": state["origin"], "said": said, "select": select, "parent": keys[start]}
        if state.get("resaved"):
            made["resaved"] = True
        context = self._still_read_so(state, made, changed) if all(
            op.get("op") in QUICK for op in ops[start:]) else None
        if context is not None:
            made["quick"], made["context"] = sorted(changed), context
            if "flags" in state:
                made["flags_before"] = state["flags"]

        if "spans" in state:
            made["spans"] = state["spans"]
        relaid = any(relays(op) for op in ops[start:])
        if relaid or state.get("fresh"):
            made["fresh"] = True
        if "views" in state and not relaid:     # (relaid: found again in `laid_out`)
            moved = _mover(tree, counted(state), counted(made), state["tree"])
            made["views"] = {how: {"starts": moved(view["starts"]), "pages": {},
                                   "lines": moved(view["lines"]), "was": view["was"]}
                             for how, view in state["views"].items()}
        return self.put(keys[-1], made)

    @staticmethod
    def _still_read_so(state: dict, made: dict, changed: set) -> dict | None:
        """Whether every bar not in `changed` is read now as it was in
        `state`, and if so what the new state's parts are counted as.  Only
        the changed bars are looked at, so a press on a long piece costs no
        more than on a short one; `tests/test_desk_quick.py` makes three
        hundred presses at random and holds every bar against a full count."""
        if not changed:
            return None
        tree, context = made["tree"], {}
        for part_id in {p for p, _m in changed}:
            was, now = edits._part(state["tree"], part_id), edits._part(tree, part_id)
            old, new = was.findall("measure"), now.findall("measure")
            if len(old) != len(new) or _bar_context(old[0]) != _bar_context(new[0]):   # (divisions)
                return None
            held = _part_context(state, part_id)
            lost = set()
            for p, m in changed:
                if p != part_id:
                    continue
                if m in held["resting"] or not 0 <= m < len(new) or _bar_context(old[m]) != _bar_context(new[m]):
                    return None
                before, after = _voices(old[m]), _voices(new[m])
                if after - set(held["layers"]):
                    return None             # a voice the part did not have
                lost |= before - after
            if lost and passages.layers(now) != held["layers"]:
                return None
            if _reaching(now) != held["reaching"]:
                return None
            context[part_id] = held
        if len(counted(made)) != len(counted(state)):
            return None
        return {**state.get("context", {}), **context}

    def quick(self, shelf, ops: list[dict]) -> dict | None:
        """What a press changed, without a page drawn: {"bars" it changed as
        the editor needs them, "said", "select", "flags", "measures"}; the
        rest of what `preview` tells is as it was.  None where the edit may
        have changed how other bars are read too: then the page has to be
        drawn first.  Raises `Stopped` like `replay`."""
        state = self.replay(shelf, ops)
        changed = state.get("quick")
        if changed is None:
            return None
        tree = state["tree"]
        parts = [p.get("id") for p in tree.getroot().findall("part")]
        bars = edits.model(tree, {edits.measure_id(parts.index(p), m) for p, m in changed}, self.bars,
                           state["context"])
        if len(self.bars) > 4000:
            self.bars.clear()
        found = self.several(state)
        return {"bars": bars, "said": state["said"], "flags": flagged(state),
                "measures": found[self.papers.pressed(found, ops)].end if found else len(counted(state)),
                "select": [edits.note_id(parts.index(p), m, n) for p, m, n in state["select"] if p in parts]}

    def line(self, shelf, ops: list[dict], how: viewer.Print, where: dict) -> dict | None:
        """One line of the page shown, drawn with a press's edits before the
        page is (2026-12-22): {"svg" its bars' groups, "defs" the glyphs they
        use, "id" what those are named after, "first", "bars" the bars pressed
        as the editor needs them}, or None where it cannot be drawn alone.

        `where` says which bars are on the screen: the line's {"first", "end"}
        (`end` not included) and the page's {"from", "through"}.  The presses
        since the last state kept here are made on those bars alone and not on
        the piece, so what it costs does not grow with the piece: on the
        1,313-bar stress part the page is 260 ms in Pyodide and the edit alone
        60.  The page is drawn behind it as ever and is what stays; this keeps
        nothing."""
        keys = self.keys(shelf.id, ops)
        kept = next((k for k in range(len(ops), -1, -1) if self.get(keys[k]) is not None), None)
        if self.papers is not None:
            state = self.get(keys[kept]) if kept is not None else self.replay(shelf, ops)
            if self.several(state):
                return self.papers.along("line", shelf, state, ops, how, where)
        # (what the page is with it is told of the whole piece only: `quick`, which is asked next, then finds that made)
        if kept is None or len(ops) - kept > LINE_OPS or "was" in where:
            kept, state = len(ops), self.replay(shelf, ops)
        else:
            state = self.get(keys[kept])
        if any(op.get("op") not in LINED for op in ops[kept:]):
            return None
        tree, first, end = state["tree"], where["first"], where["end"]
        bars = len(counted(state))
        # (some bars round it, for what reaches over its barlines)
        before, stop = max(first - LINE_ROUND, 0), min(end + LINE_ROUND, bars)
        if not 0 <= before <= first < end <= bars:
            return None
        opens = first == where["from"] and first in viewer.page_breaks(tree, viewer.movement_starts(tree), how.movements)
        part = one_page.excerpt(tree, before, stop, opens and before == first)
        at, changed = [len(p.findall("measure")) for p in part.getroot().findall("part")], set()
        for op in ops[kept:]:
            moved = {**op, **{key: op[key] - before for key in ("measure", "to_measure") if key in op}}
            if not all(first - before <= moved[key] < end - before for key in ("measure", "to_measure") if key in moved):
                return None
            try:
                changed.update(edits.apply(part, moved).bars)
            except edits.Refused:
                return None                     # said by `quick`, which makes it on the piece
        if at != [len(p.findall("measure")) for p in part.getroot().findall("part")]:
            return None
        if any(not first - before <= m < end - before for _p, m in changed):
            return None
        parts = [p.get("id") for p in tree.getroot().findall("part")]
        flags = _flags_again(part, [{**f, "measure": f["measure"] - before} for f in flagged(state)],
                             sorted(changed))
        # (the page's own rule for a bar being written into: `drawn`)
        short = any(where["from"] <= f["measure"] + before < where["through"] and f["edited"] for f in flags)
        kept_whole = kept == len(ops)
        made = self._alone(shelf, state, part, before, stop, how, where, short,
                           self._across_was(shelf, ops, where) if kept_whole else None, keep=kept_whole)
        if made is None:
            return None
        svg, text = made["svg"], one_page.system_with(made["svg"], first, end)
        if text is None:
            return None
        held = {p: _part_context(state, p) for p in {p for p, _m in changed}}
        told = edits.model(part, {edits.measure_id(parts.index(p), m) for p, m in changed}, None,
                           {p: {**held[p], "joined": {k - before: n for k, n in held[p]["joined"].items()}}
                            for p in held}) if changed else []
        called = re.search(r'<svg[^>]*\sid="([^"]+)"', svg)
        defs = re.search(r"<defs>(.*?)</defs>", svg, re.S)
        return {"svg": text, "defs": defs.group(1) if defs else "", "id": called.group(1) if called else "",
                "first": first, "bars": [_further(bar, before, papers.before(tree)) for bar in told],
                # what the page is with it, where that is known by now (`settle`)
                **({"page": self.settle(shelf, ops, how, where, drawing=False)} if "was" in where and kept_whole else {})}

    def _alone(self, shelf, state: dict, part: ET.ElementTree, before: int, stop: int, how: viewer.Print, where: dict,
               short: bool, across: tuple[bool, bool] | None, keep: bool = True, natural: bool = False) -> dict | None:
        """The line `where` drawn by itself (`viewer.Print.line`), `part` being
        the piece's bars `before` to `stop` with the edits made: {"svg", and
        how high it is and how wide its bars are (`standing`)}.  That is kept with
        the state (`keep`: the state holds every edit in `part`).  `natural`:
        the widths in any case, and not only where the lines may break anew."""
        tree, first, end, bars = state["tree"], where["first"], where["end"], len(counted(state))
        opens = first == where["from"] and first in viewer.page_breaks(tree, viewer.movement_starts(tree), how.movements)
        mixed = _one_line(part, first - before, end - before) and _mixed(tree, where["from"], where["through"])
        if _key_on_drums(tree, where["from"], end):
            return None
        named = viewer.labelled(tree, how)
        if named and end == bars:
            return None                         # drawn out to the margin or not as the page has it
        wider = any(m.get(edits.EDITED) == edits.WIDER for m in [
            *tree.getroot().find("part").findall("measure")[where["from"]:first],
            *part.getroot().find("part").findall("measure")[first - before:]])
        drawn = how.line(part, shelf.title(), named, before, first - before, end - before, stop - before,
                         first == where["from"], opens, mixed, {"measureMinWidth": 30} if short else None,
                         end == bars and wider, across, natural or (wider and not named and "was" in where))
        if drawn is None:
            return None
        svg, natural, reach = drawn
        # How far down the line reaches is told by where the bars drawn after it begin: they reach down themselves, and
        # that came out a unit (a tenth of a pixel) otherwise with nothing in them changed (2026-12-22).
        after = next((y for bar, y in standing.tops(svg) or [] if bar >= end), None)
        stands = {"after": after, "bars": [int(n) for n in one_page._BAR.findall(svg) if first <= int(n) < end], "staves": standing.staves(svg, first), "foot": standing.foot(svg), "reach": reach, "short": short,
                  "widths": standing.widths(natural) if natural else None}
        if keep:
            state.setdefault("alone", {})[how, first, end] = stands
        return {"svg": svg, **stands}

    def _excerpt(self, state: dict, how: viewer.Print, where: dict) -> tuple[ET.ElementTree, int, int]:
        """The bars a line is drawn alone with, and which of the piece they are."""
        tree, first = state["tree"], where["first"]
        before, stop = max(first - LINE_ROUND, 0), min(where["end"] + LINE_ROUND, len(counted(state)))
        opens = first == where["from"] and first in viewer.page_breaks(tree, viewer.movement_starts(tree), how.movements)
        return one_page.excerpt(tree, before, stop, opens and before == first), before, stop

    def _across_was(self, shelf, ops: list[dict], where: dict) -> tuple[bool, bool] | None:
        """What reached over the ends of a line on the page shown, `where["was"]`
        edits long: a line is held against that one drawn with the same bars round it."""
        was = where.get("was")
        if was is None or not 0 <= was <= len(ops):
            return None
        state = self.get(self.keys(shelf.id, ops)[was])
        return self._across(state, where) if state is not None else None

    @staticmethod
    def _across(state: dict, where: dict) -> tuple[bool, bool] | None:
        held, key = state.setdefault("across", {}), (where["first"], where["end"], where["first"] == where["from"])
        if key not in held:
            tree, first, end = state["tree"], where["first"], where["end"]
            before = max(first - LINE_ROUND, 0)
            cut = ET.Element("score-partwise")
            for part in tree.getroot().findall("part"):
                ET.SubElement(cut, "part").extend(part.findall("measure")[before:end + LINE_ROUND])
            held[key] = one_page.reaching_over(ET.ElementTree(cut), first - before, end - before, key[2])
        return held[key]

    def _changed_since(self, shelf, ops: list[dict], was: int) -> set[tuple[str, int]] | None:
        """The bars changed by the edits after the first `was`, where every one
        of those left the other bars read as they were (`_still_read_so`); else None."""
        keys = self.keys(shelf.id, ops)
        key, changed = keys[-1], set()
        while key != keys[was]:
            state = self.get(key)
            if state is None or state.get("quick") is None or state.get("parent") not in keys[was:]:
                return None
            changed.update(state["quick"])
            key = state["parent"]
        return changed

    @staticmethod
    def _otherwise(old: ET.ElementTree, new: ET.ElementTree, first: int, through: int) -> set[tuple[str, int]] | None:
        """The bars of a page that are not the same in two files, read note by
        note: for an edit after which other bars may be read another way (a
        tie, a new voice), which `_changed_since` cannot tell of.  None where
        the pages do not begin alike or have other bars."""
        was, now = old.getroot().findall("part"), new.getroot().findall("part")
        out: set[tuple[str, int]] = set()
        for a, b in zip(was, now):
            x, y = a.findall("measure"), b.findall("measure")
            if len(x) != len(y) or a.get("id") != b.get("id"):
                return None
            if first and one_page.stated(x, first) != one_page.stated(y, first):
                return None
            for m in range(first, min(through + 1, len(x))):
                if x[m] is not y[m] and not _alike(x[m], y[m]):
                    out.add((a.get("id"), m))
        return out if len(was) == len(now) else None

    def settle(self, shelf, ops: list[dict], how: viewer.Print, where: dict, plain: dict | None = None,
               drawing: bool = True) -> dict:
        """The page shown with the edits after its first `where["was"]` on it,
        without its being drawn (2026-12-22): {"tops" how far down each of its lines
        stands, "frame" what the next question is asked with}.  Every line of it is as it
        was drawn but those pressed, which are as `line` draws them.  Where that
        is not certain, {"need"}: "was", the lines as they were have to be drawn
        first (`drawing`); "plain", the page has to be measured (`plain`,
        `Desk.plain`); "page", it has to be drawn.

        `where` says what is on the screen: as `line`'s, and "was", "lines" the bars its
        lines begin with, "tops" how far down they stand and "frame", what came with the page."""
        if self.papers is not None:
            state = self.kept(shelf.id, ops)
            if state is not None and self.several(state):
                return self.papers.along("settle", shelf, state, ops, how, where, plain, drawing)
        page, was, frame = {"need": "page"}, where.get("was"), where.get("frame")
        if frame is None:
            # A page that does not say how it was laid out (a 0.8.1 server's) is not told from.  Worked out from the same
            # edits it was right until one was drawn before a save and told from after it: every bar as wide as before
            # (2026-12-22, `test_a_page_that_does_not_say_how_it_was_laid_out_is_not_told_from`).
            return page
        keys = self.keys(shelf.id, ops)
        now = self.get(keys[-1])
        old = self.get(keys[was]) if was is not None and 0 <= was <= len(ops) else None
        if now is None or old is None:
            return page
        first, through, shown, stood = where["from"], where["through"], where["lines"], where["tops"]
        changed = self._changed_since(shelf, ops, was)
        told = changed is None                  # whether more has to be told of the page than `quick` can
        if told and not drawing:
            return {"need": "was"}
        if changed is None and all(op.get("op") in LINED and not relays(op) for op in ops[was:]):
            changed = self._otherwise(old["tree"], now["tree"], first, through)
        if changed is None:
            return page
        # (one written as it was is marked as worked on too, and its line laid out again)
        changed = changed | {(a.get("id"), m) for a, b in zip(old["tree"].getroot().findall("part"), now["tree"].getroot().findall("part"))
                             for m, (x, y) in enumerate(zip(a.findall("measure")[first:through], b.findall("measure")[first:through]), first)
                             if x.get(edits.EDITED) != y.get(edits.EDITED)}
        if len(shown) != len(stood) or shown[:1] != [first] or any(not first <= m < through for _p, m in changed):
            return page
        tree, bars = now["tree"], len(counted(now))
        lead = tree.getroot().find("part").findall("measure")
        short = any(first <= f["measure"] < through and f["edited"] for f in flagged(now))
        if short != frame["short"]:
            return page
        stop = next((b for b in sorted(viewer.page_breaks(tree, viewer.movement_starts(tree), how.movements)) if b > first), bars)
        if through > stop:
            return page
        named = viewer.labelled(tree, how)
        until = how.kept_until(tree, first, frame["lines"], named)
        pressed = sorted({shown[one_page.page_of(shown, m)] for _p, m in changed})
        if set(pressed) - {where["first"]}:
            return page                         # (an edit may write on into the next bar: another line than the one drawn)
        # (a line ends where the next one's first bar no longer goes on it, so that bar is the line's too)
        ahead = {shown[k - 1] for k, bar in enumerate(shown) if k and any(m == bar for _p, m in changed)}
        for bar in {m for _p, m in changed} & {*shown[1:], through}:
            if any(node.find("clef") is not None or node.find("key") is not None or node.find("time") is not None
                   for one in (old, now) for part in one["tree"].getroot().findall("part")
                   for node in part.findall("measure")[bar].findall("attributes")):
                return page                     # what the bar begins with is printed at the end of the line before
        loose = set(frame["loose"])
        if until != frame["until"] and (short or standing.headed_before(tree, first)):
            # A line given to the engraver is only known to hold as it was given: its bars are drawn narrower than any
            # was laid out, or the piece was laid out with more room taken by its clefs than the page alone has.
            loose |= {b for b in shown if until is None or frame["until"] is None or until > frame["until"] or until <= b < frame["until"]}
        if until is None:
            if frame["lines"] != shown:
                return page
            loose |= set(pressed) | ahead
        else:
            if len(loose - set(pressed)) > 2 or any(
                    breaks.chosen_at(m) for m in lead[first:through + 1]):
                return page
            if loose - set(pressed) and not drawing:
                return {"need": "was"}
        if through == stop and len(shown) > 1 and pressed[-1:] >= shown[-2:-1]:
            return page                         # the last line is as wide as the one before it has it
        clefs = [state["clefs"] if "clefs" in state else state.setdefault("clefs", _clefs(state["tree"])) for state in (now, old)]
        if clefs[0] != clefs[1] and {k: v for k, v in clefs[0].items() if first <= k[1] <= through} != {
                k: v for k, v in clefs[1].items() if first <= k[1] <= through}:
            return page                         # a note written may let a clef before it be seen
        heads = standing.heads([part.findall("measure")[first:through + 1] for part in tree.getroot().findall("part")], first)
        begun = {k for k in range(first, min(through + 1, bars)) if (k in frame["lines"] if until is None or k <= until else any(
            "yes" in (p.get("new-system"), p.get("new-page")) for p in lead[k].findall("print")))}
        for line in sorted(loose - set(pressed)) if until is not None else []:
            # Something in it changed while the lines were kept: whether it would still break there.
            its = {**where, "first": line, "end": [*shown, through][shown.index(line) + 1]}
            its_own = self._alone(shelf, now, *self._excerpt(now, how, its), how, its, short, None, natural=True)
            if its_own is None or not its_own["widths"] or not standing.breaks_hold(
                    its_own["widths"], line, its["end"], viewer.page_size(how.profile)[0], begun, heads, its["end"] == stop):
                return page
        moves: dict[int, tuple[int, int]] = {}
        for line in pressed:
            if _repeated(tree, max(line - LINE_ROUND, 0), [*shown, through][shown.index(line) + 1] + LINE_ROUND):
                return page                     # the sign over a line cut out may be another
            if any(_loose_tie(state["tree"], line, [*shown, through][shown.index(line) + 1]) for state in (old, now)):
                return page
            at = shown.index(line)
            its = {**where, "first": line, "end": shown[at + 1] if at + 1 < len(shown) else through}
            if not _clefs_alone(tree, clefs[0], its["first"], its["end"]):
                return page
            across = [self._across(state, its) for state in (old, now)]
            if None in across:
                return page
            touched = {(p, m) for p, m in changed if its["first"] <= m < its["end"]}
            if any(a or b for a, b in across) and any(
                    node.tag in _REACHING for part in tree.getroot().findall("part") for p, m in touched
                    if p == part.get("id") for node in part.findall("measure")[m].iter()):
                return page                     # what is drawn on the line beside it may be another
            both = (any(a for a, _b in across), any(b for _a, b in across))
            stands = []
            for state in (now, old):
                its_own = state.get("alone", {}).get((how, its["first"], its["end"]))
                other = stands[0]["reach"] if stands else None
                if its_own is None or its_own["short"] != short or (other and its_own["reach"] != other) or (
                        until is not None and its_own["widths"] is None):
                    if not drawing:
                        return {"need": "was"}
                    its_own = self._alone(shelf, state, *self._excerpt(state, how, its), how, its, short, both,
                                          natural=until is not None)
                if its_own is None or its_own["staves"] is None or its_own["foot"] is None:
                    return page
                stands.append(its_own)
            is_, had = stands
            if is_["reach"] != had["reach"] or len(is_["staves"]) != len(had["staves"]):
                return page
            if until is not None:
                last = its["end"] == stop
                if is_["widths"] is None or not standing.breaks_hold(
                        is_["widths"], line, its["end"], viewer.page_size(how.profile)[0], begun, heads, last):
                    return page
                # A line's first bar made narrower may go on the line before, and a last bar whose words then
                # stand out over its end is kept with the next.
                begins, ends = max((b for b in is_["widths"] if b <= line), default=line), max((b for b in is_["widths"] if b < its["end"]), default=line)
                for bar, matters in ((begins, line not in (first, until) and line not in begun), (ends, not last and any(
                        part.findall("measure")[ends].find("direction") is not None for part in tree.getroot().findall("part")))):
                    if matters and any(m == bar for _p, m in touched) and (bar not in had["widths"] or _wide(is_["widths"], bar) < _wide(had["widths"], bar)):
                        return page
            told = told or is_["bars"] != had["bars"]           # (a rest of several bars written into: bars not told yet)
            down = {a - b for a, b in zip(is_["staves"], had["staves"])}
            low = "foot" if is_["after"] is None else "after"
            if had[low] is None or (had["after"] is None) != (is_["after"] is None):
                return page
            if len(down) > 1 or (len(is_["staves"]) > 1 and is_[low] != had[low]):
                return page                     # the staves of a line stand otherwise to one another
            moves[at] = (down.pop(), is_[low] - had[low])
        tops, ruler = list(stood), frame.get("plain")
        if any(a or h for a, h in moves.values()):
            if any(len(part.findall("measure")) and edits.frames(part)[first].staves > 1 for part in tree.getroot().findall("part")) or len(
                    tree.getroot().findall("part")) > 1:
                return page
            if ruler is None and plain is None:
                return {"need": "plain"}
            grown = sum(h for _a, h in moves.values())

            def moved(one: dict, sign: int) -> dict:
                """The page as it stood before the presses since, or after them."""
                down = [y + sign * (sum(h for k, (_a, h) in moves.items() if k < at) + moves.get(at, (0, 0))[0])
                        for at, y in enumerate(one["tops"])]
                return {**one, "tops": down, "foot": one["foot"] + sign * grown}
            if plain is not None:
                before, after, since = moved(plain, -1), {**plain, "grown": 0}, 0
            else:
                since = ruler.get("grown", 0) + grown
                before, after = ruler, {**moved(ruler, 1), "grown": since}
            if before["first"] != shown or not (since <= 0 or (since <= standing.DRIFT and after["less"])) or not (
                    since >= 0 or (-since <= standing.DRIFT and after["more"])):
                return page                     # a line may go on the next page, or come from it
            height, last = viewer.page_size(how.profile)[1], through == stop
            if how.options.get("justifyVertically"):
                stands = standing.still_spread(before, after, height, last, first == papers.lead(tree), stood)
            else:
                stands = after["tops"] if before["tops"] == stood else None
            if stands is None:
                return page
            tops, ruler = stands, after
        if until is not None:                   # (those before it end where they were told to, not where they had to)
            loose = {b for b in loose | set(pressed) | ahead if b < until}
        return {"tops": tops, **({"told": self._tell(shelf, now, range(first, through))} if told else {}),
                "frame": {"lines": frame["lines"], "loose": sorted(loose), "short": short, "until": until, "plain": ruler}}

    def plain(self, shelf, ops: list[dict], how: viewer.Print, where: dict) -> dict | None:
        """The page shown with these edits, drawn to be measured
        (`standing.plain`): what `settle` asks for once a page."""
        state = self.replay(shelf, ops)
        if self.several(state):
            return self.papers.along("plain", shelf, state, ops, how, where)
        view = self.laid_out(shelf, state, how)
        starts = one_page.unkept(state["tree"], view["starts"])
        if where["from"] not in starts:
            return None
        short = any(where["from"] <= f["measure"] < where["through"] and f["edited"] for f in flagged(state))
        return how.plain(state["tree"], shelf.title(), starts, starts.index(where["from"]), view["lines"],
                         {"measureMinWidth": 30} if short else None, where["lines"], where["through"])

    def _frame(self, state: dict, how: viewer.Print, shown: list[int], first: int, through: int) -> dict:
        """What `settle` has to know of how a page was laid out whose lines begin with the bars `shown`."""
        view, tree = state["views"][how], state["tree"]
        until = how.kept_until(tree, first, view["lines"], viewer.labelled(tree, how))
        # Lines that a layout of the file may break elsewhere: kept as they were with something in them changed.
        fixed = [b for b in shown if until is None or b < until]
        ends = [*shown[1:], through + 1]
        worked = [k for part in tree.getroot().findall("part") for k, m in enumerate(part.findall("measure")[first:through], first)
                  if m.get(edits.EDITED) is not None]
        # (as it was drawn: a bar that does not add up and stood on the page until it was drawn so wide is on the next
        # one now, and the page after the next press is not drawn so)
        short = view.get("short", {}).get(first, any(first <= f["measure"] < through and f["edited"] for f in flagged(state)))
        return {"lines": [b for b in view["lines"] if first <= b < through], "short": short, "until": until,
                "loose": [b for b, end in zip(shown, ends) if b in fixed and (state.get("resaved") or any(b <= k <= end for k in worked))]}

    def laid_out(self, shelf, state: dict, how: viewer.Print) -> dict:
        """Where the pages of the edited file begin, drawn this way, and the
        pages of it drawn so far."""
        views = state.setdefault("views", {})
        if how not in views and state.get("fresh"):
            # Laid out from this file, as the viewer lays out a saved one.
            tree = edits.finish(copied(state["tree"]))
            index = viewer.index_of(how.pages(tree, shelf.title()), tree)
            views[how] = {"starts": _starts(index), "pages": {}, "lines": _lines(index), "was": []}
        if how not in views:
            index = shelf.index(how)
            lines = _lines(index)
            moved = _mover(state["tree"], list(range(len(index["numbers"]))), counted(state))
            first = _starts(index)
            views[how] = {"starts": moved(first), "pages": {}, "lines": moved(lines), "was": first}
        return views[how]

    def drawn(self, shelf, state: dict, how: viewer.Print, page: int, measure: int | None
              ) -> tuple[int, str]:
        """The page asked for, or the one a bar is on: its number from 0 and
        the drawing.  Only that page is drawn (`one_page`)."""
        tree = state["tree"]
        if not counted(state):
            return 0, ""
        view = self.laid_out(shelf, state, how)
        view["starts"] = one_page.unkept(tree, view["starts"])
        while True:
            starts = view["starts"]
            at = min(max(page if measure is None else one_page.page_of(starts, measure), 0),
                     len(starts) - 1)
            first = starts[at]
            if first not in view["pages"]:
                bars = len(counted(state))
                end = starts[at + 1] if at + 1 < len(starts) else bars
                before = [*view["was"], len(counted(state, "origin"))]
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
                # A page that came out ending elsewhere than it was thought to is not what the same edits drawn
                # again give (its last line was spaced with other bars after it): the next one is not told from it.
                ends = view["starts"][at + 1] if at + 1 < len(view["starts"]) else bars
                view.setdefault("short", {})[first] = short if ends == end else None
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
        try:
            how = viewer.Print.of(**{"profile": "page", **(view or {})})
        except TypeError:
            raise ValueError("A page cannot be drawn that way.") from None
        state = self.replay(shelf, ops)
        if self.several(state):
            return self.papers.preview(shelf, state, ops, how, page, focus)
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
                measure = min(max(at, 0), len(counted(state)) - 1)
        shown = self.shown(shelf, state, ops, how, (page or 1) - 1, measure)
        return {**self._tell(shelf, state, shown.pop("places")), "pages": len(shown["starts"]), **shown}

    def shown(self, shelf, state: dict, ops: list[dict], how: viewer.Print, page: int, measure: int | None) -> dict:
        """One page of the edited file drawn, the one asked for (from 0) or the
        one a bar is on, and where it stands in the piece: what `preview`
        tells of the page, and the `places` of its bars."""
        tree = state["tree"]
        if measure is not None and ops and ops[-1].get("op") == "break":
            # A break set or taken out moves where the pages begin, and only
            # drawing the page before says where the bar now is: drawn first,
            # the bar is shown on the page that holds it (the owner,
            # 2026-12-12: a page break taken out, its bars shown on "end of
            # page 3 and start of page 4").
            starts = one_page.unkept(tree, self.laid_out(shelf, state, how)["starts"])
            before = one_page.page_of(starts, measure) - 1
            if before >= 0:
                self.drawn(shelf, state, how, before, None)
        at, svg = self.drawn(shelf, state, how, page, measure)
        starts = state["views"][how]["starts"] if svg else []
        through = [*starts, len(counted(state))][at + 1] if svg else 0
        return {
            "page": at + 1, "svg": svg,
            # Verovio draws the parts' bars as one measure carrying the first
            # part's id; the bars of every part at those places are sent.
            "places": {int(found.split("-")[2]) for found in _MEASURE_ID.findall(svg)},
            # the first bar after the page
            "through": through,
            # the first bar of each page, from 0: the live drawing finds a
            # bar's page by these and keeps a page whose first bar stayed
            "starts": list(starts),
            # how it was laid out, for the next press to be drawn on it (`settle`)
            **({"frame": self._frame(state, how, [bar for bar, _y in standing.tops(svg) or []], starts[at], through)} if svg else {}),
        }

    def _tell(self, shelf, state: dict, places, of: tuple[str, ...] | None = None) -> dict:
        """What the editor is told of a state beside its page: the whole
        file, and the bars of every part (or of these) at these places."""
        tree = state["tree"]
        parts = [p.get("id") for p in tree.getroot().findall("part")]
        shown = [p for p, part in enumerate(parts) if of is None or part in of]
        bars = edits.model(tree, {edits.measure_id(p, m) for p in shown for m in places},
                           self.bars, {parts[p]: _part_context(state, parts[p]) for p in shown})
        if "whole" not in state:
            state["whole"] = self.whole(shelf, state, parts)
        if len(self.bars) > 4000:
            self.bars.clear()
        return {**state["whole"], "bars": bars, "said": state["said"],
                "select": [edits.note_id(parts.index(p), m, n) for p, m, n in state["select"] if p in parts]}

    def whole(self, shelf, state: dict, parts: list[str]) -> dict:
        """What the editor is told of the whole file, whichever page it shows."""
        tree = state["tree"]
        root, bars = tree.getroot(), counted(state)
        if "spans" not in state:
            state["spans"] = shelf.spans()
        spans = edits.spans(state["spans"], tree) if state["spans"] else []

        def called(tag: str) -> list[str]:
            return [(root.findtext(f"part-list//score-part[@id='{p}']/{tag}") or "").strip() for p in parts]

        def scanned(part: str | None, count: int) -> list[int | None]:
            pages: list[int | None] = [None] * count if spans else []
            for span in reversed(page_spans.of_part(spans, part, parts)):        # the first that holds a bar has it
                for k in range(max(span["first_measure"], 0), min(span["first_measure"] + span["measures"], count)):
                    pages[k] = span.get("page")
            return pages
        every, sheets, staff = {p.get("id"): p for p in root.findall("part")}, [], 0
        for paper in self.several(state):
            # Each printed part's own bars: one answer does not do for all of them.
            sheets.append({"parts": list(paper.parts), "staff": staff, "first": paper.first, "bars": paper.end - paper.first,
                           "numbers": [m.get("number") for m in every[paper.parts[0]].findall("measure")[:paper.end]],
                           "origins": edits.origins(tree, paper.parts[0])[:paper.end], "scan_pages": scanned(paper.parts[0], paper.end)})
            staff += viewer.staves_in(tree, paper.parts)
        return {"measures": len(bars), "parts": parts, "origins": bars,
                "names": called("part-name"), "shorts": called("part-abbreviation"),
                "numbers": [m.get("number") for m in root.find("part").findall("measure")]
                if parts else [],
                "flags": flagged(state),
                # of several printed parts, each one's ids: an edit that goes
                # through a whole score goes into one of them (`alone`)
                "printed": [s["parts"] for s in sheets] or page_spans.printed(spans, parts),
                **({"sheets": sheets} if sheets else {}),
                # the piece's details and its movements as the edits leave them
                "front": front_matter.describe(tree),
                # (where there are `sheets`, the first's)
                "scan_pages": scanned(None, len(bars))}
