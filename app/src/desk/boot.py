"""Python's side of the editor on the device (`desk.worker.ts`).

The editor's own code (`sheeets/server/desk.py` and what it uses) runs here
unchanged, in Pyodide, from `sheeets.zip` (`tools/desk_bundle.py` makes it).
What that code imports and the editor never calls (a web server, a database,
picture libraries, the engines) is stood in for by `Absent`; the engraver is
Verovio's own build for browsers, which JavaScript hands over.
"""

import gc
import json
import os
import sys
import types
from importlib.abc import Loader, MetaPathFinder
from importlib.machinery import ModuleSpec
from xml.etree import ElementTree as ET

ABSENT = ("fastapi", "pydantic", "fitz", "PIL", "numpy", "verovio", "sheeets.server.store",
          "sheeets.server.auth", "sheeets.recognize")


class Absent:
    """Whatever an absent module was asked for."""

    def __init__(self, *_args, **_kwargs) -> None:
        pass


class _Empty(types.ModuleType):
    __path__: list = []

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return Absent


class _Absences(MetaPathFinder, Loader):
    def find_spec(self, name, path=None, target=None):
        if any(name == one or name.startswith(one + ".") for one in ABSENT):
            return ModuleSpec(name, self, is_package=True)
        return None

    def create_module(self, spec):
        return _Empty(spec.name)

    def exec_module(self, module) -> None:
        pass


sys.meta_path.insert(0, _Absences())

from sheeets import edits, passages, sounding                     # noqa: E402
from sheeets.server import desk, render, viewer         # noqa: E402


def engraver(made) -> None:
    """Draw with this toolkit of Verovio's (its JavaScript object) from now on."""

    class Toolkit:
        """Verovio as Python's own package has it."""

        def setOptions(self, options: dict) -> None:
            made.setOptions(json.dumps(options))

        def __getattr__(self, name):
            return getattr(made, name)

    def toolkit(page_width_px: int = 2100, page_height_px: int = 2970):
        made.resetOptions()
        one = Toolkit()
        one.setOptions(render.options(page_width_px, page_height_px))
        return one

    render.toolkit = toolkit
    with open(os.path.join(os.path.dirname(__file__), "glyphs.json"), encoding="utf-8") as packed:
        glyphs = json.load(packed)
    render._glyph = lambda code: tuple(glyphs[code])


class Shelf:
    """A version as the app was sent it."""

    def __init__(self, version: str, music, title: str, spans: str) -> None:
        self.id, self._music, self._title = version, music, title
        self._spans, self.indexes = json.loads(spans), {}

    def source(self) -> ET.ElementTree:
        if not isinstance(self._music, str):
            # A version saved here: its file, written out only when it is
            # read again from the start (an undo back past what is kept).
            self._music = ET.tostring(edits.finish(desk.copied(self._music)).getroot(), encoding="unicode")
        return ET.ElementTree(ET.fromstring(self._music))

    def spans(self) -> list:
        return self._spans

    def title(self) -> str:
        return self._title

    def index(self, how: viewer.Print) -> dict:
        return self.indexes[how]

    def page(self, how: viewer.Print, page: int) -> None:
        return None             # drawn here, which is quicker than asking for it


_desk = desk.Desk(keep=12)
_shelf = None
# The versions that lie here, by id: the one put last and those saved from it.
# An undo back past a save is counted from the version before it, which was
# fetched, read and laid out all over again (`put`) while the presses after it
# waited (2026-12-22).  The app says which it is done with (`drop`).
_shelves: dict = {}


def can() -> str:
    """What this code does that an older one did not, for an app newer than
    its server: "versions", a call says which version it counts from;
    "line" (`line`); "warm" (`warm`); "settle" (`settle`, `plain`, and the
    page with a line)."""
    return json.dumps(["versions", "line", "warm", "settle"])


def _from(body: dict):
    """The version a call counts from: the one it names, else the last put."""
    return _shelves[body["version"]] if "version" in body else _shelf


def drop(version: str) -> None:
    """A version the app will not count from again."""
    if _shelf is None or _shelf.id != version:
        _shelves.pop(version, None)


def drawn_by() -> str:
    """What names this code's way of drawing, as the server's kept pages are
    named (`render.LAYOUT`, `viewer.VIEW`): pages kept on the device from
    another are drawn again."""
    return f"{render.LAYOUT}.{viewer.VIEW}"


def put(version: str, music: str, title: str, spans: str) -> None:
    global _shelf
    _shelf = _shelves[version] = Shelf(version, music, title, spans)


def laid(view: str, index: str, version: str | None = None) -> None:
    """Where the pages of the version begin, drawn one way: the server's index."""
    (_shelf if version is None else _shelves[version]).indexes[viewer.Print.of(**{"profile": "page", **json.loads(view)})] = json.loads(index)


def preview(asked: str) -> str:
    """{"ops", "view", "page"?, "focus"?} as `edit/preview` answers it; a
    refused edit as {"refused", "op"}."""
    body = json.loads(asked)
    try:
        return json.dumps(_desk.preview(_from(body), body["ops"], body.get("page"), body.get("focus"), body.get("view")))
    except desk.Stopped as stopped:
        return json.dumps({"refused": str(stopped), "op": stopped.op})


def quick(asked: str) -> str:
    """{"ops"}: what the last press changed, before its page is drawn
    (`desk.Desk.quick`); null where the page has to be drawn first, and a
    refused edit as {"refused", "op"}."""
    body = json.loads(asked)
    try:
        return json.dumps(_desk.quick(_from(body), body["ops"]))
    except desk.Stopped as stopped:
        return json.dumps({"refused": str(stopped), "op": stopped.op})


def line(asked: str) -> str:
    """{"ops", "view", "where"}: the line pressed, before its page is drawn
    (`desk.Desk.line`); null where it cannot be drawn alone."""
    body = json.loads(asked)
    try:
        how = viewer.Print.of(**{"profile": "page", **(body.get("view") or {})})
        return json.dumps(_desk.line(_from(body), body["ops"], how, body["where"]))
    except desk.Stopped:
        return "null"           # said by `quick`


def settle(asked: str) -> str:
    """{"ops", "view", "where", "plain"?}: how the page stands with the line
    pressed on it (`desk.Desk.settle`), or what is needed to say so."""
    body = json.loads(asked)
    try:
        how = viewer.Print.of(**{"profile": "page", **(body.get("view") or {})})
        shelf = _from(body)
        _desk.replay(shelf, body["ops"])
        return json.dumps(_desk.settle(shelf, body["ops"], how, body["where"], body.get("plain")))
    except desk.Stopped:
        return '{"need": "page"}'


def plain(asked: str) -> str:
    """{"ops", "view", "where"}: the page shown, drawn to be measured
    (`desk.Desk.plain`), which `settle` asks for once a page."""
    body = json.loads(asked)
    try:
        how = viewer.Print.of(**{"profile": "page", **(body.get("view") or {})})
        return json.dumps(_desk.plain(_from(body), body["ops"], how, body["where"]))
    except desk.Stopped:
        return "null"


def copied(asked: str) -> str:
    """A range of the version with its edits, to be pasted (`passages.copied`)."""
    body = json.loads(asked)
    try:
        return json.dumps(passages.copied(_desk.replay(_from(body), body["ops"])["tree"], body["range"]))
    except edits.Refused as refused:
        return json.dumps({"refused": str(refused)})


def saved(asked: str) -> bool:
    """The version `from` (else the last put) with these edits is a version of
    its own now.  The one before stays, to be counted from again."""
    global _shelf
    body = json.loads(asked)
    before = _shelves[body["from"]] if "from" in body else _shelf
    try:
        state = _desk.replay(before, body["ops"])
    except desk.Stopped:
        return False
    # (where its pages begin goes over too, also in the worker that draws none:
    # the index is the version's before, and its bars may be others now)
    if not state.get("fresh"):
        for how in before.indexes:
            _desk.laid_out(before, state, how)
    # The state's own file becomes the new version's, and is written out
    # only if it is asked for (`Shelf.source`): a save copied the stress part
    # twice and wrote it out, 185 ms a worker in node Pyodide and 1.0-1.6 s
    # on the owner's tablet, while a press waited (2026-12-11).  Nothing else
    # holds the state here, so it may be taken (`Desk.renamed`'s `own`).
    fresh = _desk.renamed(state, body["version"], own=True)
    _shelf = Shelf(body["version"], fresh["tree"], before.title(), json.dumps(fresh.get("spans", [])))
    _shelves[body["version"]] = _shelf
    _shelf.indexes = dict(before.indexes)        # how it can be drawn; where its pages begin is in the state
    return True


def ready_for(asked: str) -> None:
    """Have the copy the next edit is made on, while nobody waits."""
    body = json.loads(asked)
    state = _desk.kept(_from(body).id, body["ops"])
    if state is not None:
        for other in _desk.held.values():       # one copy made ahead, not one for each state undone to
            if other is not state:
                other.pop("spare", None)
        desk.shared(state, _desk.get(state.get("parent", "")))
        desk.copy_ahead(state)
    # What is kept now (a dozen copies of the file, 70,000 elements each on
    # the stress part) is left out of every later collection: Python went
    # through all of it again while a press waited, up to 137 ms in Pyodide
    # (2026-12-11).  Elements hold no cycles, so what is let go of later is
    # still freed when the last name for it goes.
    gc.freeze()


def warm(asked: str) -> None:
    """What the first press on a version needs, before there is one: its file
    read and copied, its bars counted and what reaches over its barlines
    found.  All of it stood in the first press."""
    body = json.loads(asked)
    try:
        state = _desk.replay(_from(body), body["ops"])
    except desk.Stopped:
        return
    desk.counted(state)
    desk.flagged(state)
    for part in state["tree"].getroot().findall("part"):
        desk._part_context(state, part.get("id"))
    ready_for(asked)


def sound(asked: str) -> str:
    """The version with its edits as times, to be played (`sounding.sound`)."""
    body = json.loads(asked)
    state = _desk.replay(_from(body), body["ops"])
    if "sound" not in state:
        state["sound"] = sounding.sound(state["tree"])
    return json.dumps(state["sound"])
