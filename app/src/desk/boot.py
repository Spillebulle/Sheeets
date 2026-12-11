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


def drawn_by() -> str:
    """What names this code's way of drawing, as the server's kept pages are
    named (`render.LAYOUT`, `viewer.VIEW`): pages kept on the device from
    another are drawn again."""
    return f"{render.LAYOUT}.{viewer.VIEW}"


def put(version: str, music: str, title: str, spans: str) -> None:
    global _shelf
    _shelf = Shelf(version, music, title, spans)


def laid(view: str, index: str) -> None:
    """Where the pages of the version begin, drawn one way: the server's index."""
    _shelf.indexes[viewer.Print.of(**{"profile": "page", **json.loads(view)})] = json.loads(index)


def preview(asked: str) -> str:
    """{"ops", "view", "page"?, "focus"?} as `edit/preview` answers it; a
    refused edit as {"refused", "op"}."""
    body = json.loads(asked)
    try:
        return json.dumps(_desk.preview(_shelf, body["ops"], body.get("page"), body.get("focus"), body.get("view")))
    except desk.Stopped as stopped:
        return json.dumps({"refused": str(stopped), "op": stopped.op})


def quick(asked: str) -> str:
    """{"ops"}: what the last press changed, before its page is drawn
    (`desk.Desk.quick`); null where the page has to be drawn first, and a
    refused edit as {"refused", "op"}."""
    body = json.loads(asked)
    try:
        return json.dumps(_desk.quick(_shelf, body["ops"]))
    except desk.Stopped as stopped:
        return json.dumps({"refused": str(stopped), "op": stopped.op})


def copied(asked: str) -> str:
    """A range of the version with its edits, to be pasted (`passages.copied`)."""
    body = json.loads(asked)
    try:
        return json.dumps(passages.copied(_desk.replay(_shelf, body["ops"])["tree"], body["range"]))
    except edits.Refused as refused:
        return json.dumps({"refused": str(refused)})


def saved(asked: str) -> bool:
    """The version with these edits is a version of its own now."""
    global _shelf
    body = json.loads(asked)
    try:
        state = _desk.replay(_shelf, body["ops"])
    except desk.Stopped:
        return False
    # The state's own file becomes the new version's, and is written out
    # only if it is asked for (`Shelf.source`): a save copied the stress part
    # twice and wrote it out, 185 ms a worker in node Pyodide and 1.0-1.6 s
    # on the owner's tablet, while a press waited (2026-12-11).  Nothing else
    # holds the state here, so it may be taken (`Desk.renamed`'s `own`).
    fresh = _desk.renamed(state, body["version"], own=True)
    indexes = _shelf.indexes
    _shelf = Shelf(body["version"], fresh["tree"], _shelf.title(), json.dumps(fresh.get("spans", [])))
    _shelf.indexes = indexes        # how it can be drawn; where its pages begin is in the state
    return True


def ready_for(asked: str) -> None:
    """Have the copy the next edit is made on, while nobody waits."""
    state = _desk.kept(_shelf.id, json.loads(asked)["ops"])
    if state is not None:
        desk.copy_ahead(state)
    # What is kept now (a dozen copies of the file, 70,000 elements each on
    # the stress part) is left out of every later collection: Python went
    # through all of it again while a press waited, up to 137 ms in Pyodide
    # (2026-12-11).  Elements hold no cycles, so what is let go of later is
    # still freed when the last name for it goes.
    gc.freeze()


def sound(asked: str) -> str:
    """The version with its edits as times, to be played (`sounding.sound`)."""
    state = _desk.replay(_shelf, json.loads(asked)["ops"])
    if "sound" not in state:
        state["sound"] = sounding.sound(state["tree"])
    return json.dumps(state["sound"])
