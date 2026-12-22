"""The page after a press known without its being drawn (`Desk.settle`,
2026-12-22): where it says how the page stands, that is the page drawn whole,
line for line and unit for unit; where it cannot be certain it says so."""

import json
import random
import re
from xml.etree import ElementTree as ET

import pytest

from sheeets import edits
from sheeets.server import desk, one_page, standing, viewer
from test_desk_line import DRUMS, ONE, VIEW, Shelf, a_piece, alike, as_drawn, bars_of
from test_desk_quick import a_press


def by_line(svg: str) -> list[tuple[int, int, str]]:
    """A page's lines: the bar each begins with, how far down it stands and what is on it."""
    starts, name = standing.tops(svg), re.search(r'<svg[^>]*\sid="([^"]+)"', svg).group(1)
    held: dict[int, list[str]] = {bar: [] for bar, _y in starts}
    for text in bars_of(svg):
        bar = int(one_page._BAR.search(text).group(1))
        held[max(b for b in held if b <= bar)].append(text)
    return [(bar, y, as_drawn(held[bar], name)) for bar, y in starts]


def differs(a: str, b: str) -> str:
    a, b = (text.replace('<g class="keySig" /> ', "") for text in (a, b))
    at = next((k for k, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
    return f"...{a[max(0, at - 80):at + 80]} | {b[max(0, at - 80):at + 80]}"


def apart(svg: str, first: int) -> list[int]:
    """How far below its first staff each staff of a line stands."""
    down = standing.staves(svg, first)
    return [y - down[0] for y in down]


class App:
    """The app's side of it: a page on the screen, and what a press makes of it."""

    def __init__(self, shelf, work: desk.Desk, page: int, framed: bool = True, measured: bool = False) -> None:
        self.measured, self.framed = measured, framed
        self.shelf, self.work, self.ops, self.was = shelf, work, [], 0
        self.count = {"settled": 0, "page": 0, "why": {}}
        self.show(work.preview(shelf, [], page, None, shelf.view))

    def show(self, full: dict) -> None:
        self.lines, self.frame = by_line(full["svg"]), full.get("frame")
        self.staves = [apart(full["svg"], bar) for bar, _y, _t in self.lines]
        self.first, self.through = full["starts"][full["page"] - 1], full["through"]
        self.was = len(self.ops)
        if not self.framed:                         # (the server drew it, and says nothing of how)
            self.frame = None
        if self.frame and self.measured:            # (a pause: the page drawn measured for the presses to come)
            self.frame["plain"] = self.work.plain(self.shelf, self.ops, self.shelf.how, {
                "from": self.first, "through": self.through, "lines": [bar for bar, _y, _t in self.lines]})

    def press(self, press: list[dict]) -> dict | None:
        """Makes a press as the app does; what the page is by `settle`, or None where it has to be drawn."""
        work, shelf, how = self.work, self.shelf, self.shelf.how
        ops, m = [*self.ops, *press], press[0]["measure"]
        work.quick(shelf, ops)
        self.ops = ops
        at = max(k for k, (bar, _y, _text) in enumerate(self.lines) if bar <= m)
        where = {"first": self.lines[at][0], "end": self.lines[at + 1][0] if at + 1 < len(self.lines) else self.through,
                 "from": self.first, "through": self.through, "was": self.was, "frame": self.frame,
                 "lines": [bar for bar, _y, _t in self.lines], "tops": [y for _bar, y, _t in self.lines]}
        line = work.line(shelf, ops, how, where)
        if line is None:
            return None
        got = line["page"]
        if got.get("need") == "was":
            got = work.settle(shelf, ops, how, where)
        if got.get("need") == "plain":
            measured = work.plain(shelf, ops, how, where)
            got = work.settle(shelf, ops, how, where, measured) if measured else {"need": "page"}
        if "tops" not in got:
            return None
        if apart(line["svg"], self.lines[at][0]) != self.staves[at]:
            return None                         # (`withLine`: the staves of a full page are spread too)
        texts = [text for _bar, _y, text in self.lines]
        if any("rotate(" in text or "<g transform" in text for k, text in enumerate(texts) if k == at or got["tops"][k] != self.lines[k][1]):
            return None                         # (`shifted`: the line of a glissando or of a rest of several bars on two staves is not moved)
        texts[at] = as_drawn(bars_of(line["svg"]), line["id"])
        self.lines = [(bar, y, text) for (bar, _y, _t), y, text in zip(self.lines, got["tops"], texts)]
        self.frame, self.was = json.loads(json.dumps(got["frame"])), len(ops)
        return got


def walk(shelf, seed: int, count: int, framed: bool = True, save: float = 0.0, press_of=a_press) -> dict:
    """Presses at random on a page, each held against the page drawn whole."""
    rng = random.Random(seed)
    work, whole = desk.Desk(keep=12), desk.Desk(keep=12)
    pages = max(box[0] for box in shelf.laid["boxes"])
    app, tried = App(shelf, work, rng.randint(1, pages), framed), 0
    while tried < count:
        if len(app.ops) > 8 or rng.random() < 0.03:
            was, app = app, App(shelf, work, rng.randint(1, pages), framed, rng.random() < 0.5)
            app.count = was.count
        tree = work.replay(shelf, app.ops)["tree"]
        for _ in range(400):
            press = press_of(rng, tree)
            if app.first <= press[0]["measure"] < app.through:
                break
        else:
            app.ops = [None] * 9
            continue
        ops = [*app.ops, *press]
        try:
            full = whole.preview(shelf, ops, None, {"part": 0, "measure": app.first}, shelf.view)
        except desk.Stopped:
            continue
        tried += 1
        got = app.press(press)
        if got is None:
            app.count["page"] += 1
            app.show(full)
            continue
        app.count["settled"] += 1
        its = by_line(full["svg"])
        assert [(bar, y) for bar, y, _t in app.lines] == [(bar, y) for bar, y, _t in its], (press, app.ops, [(b, y) for b, y, _t in app.lines], [(b, y) for b, y, _t in its], app.frame)
        for mine, theirs in zip(app.lines, its):
            assert alike(mine[2], theirs[2]), (press, mine[0], differs(mine[2], theirs[2]))
        assert full["through"] == app.through
    return app.count


@pytest.mark.parametrize("instruments,view,seed,least,framed", [
    (ONE, VIEW, 11, 12, True), (ONE, VIEW, 12, 12, True), (DRUMS, VIEW, 13, 0, True), (ONE, {"profile": "page"}, 14, 12, True),
    (ONE, VIEW, 15, 12, False)])
def test_a_page_settled_is_the_page_drawn_whole(instruments, view, seed, least, framed):
    shelf = Shelf(a_piece(instruments, 60), view)
    count = walk(shelf, seed, 60, framed)
    print(count)
    assert count["settled"] >= least


@pytest.mark.parametrize("alter, loose", [("", False), ("<alter>-1</alter>", True)])
def test_a_tie_to_a_note_made_flat_is_a_loose_one(alter, loose):
    """The engraver passes that note by and ties to one far on, or to the end of
    the line, by what else is on the page: a line drawn alone had no tie where
    the page had one across it (found by a walk on a real part, 2026-12-22)."""
    note = "<note><pitch><step>C</step>{}<octave>5</octave></pitch><duration>4</duration><tie type='{}'/></note>"
    tree = ET.ElementTree(ET.fromstring(
        "<score-partwise><part id='P1'>" + "".join(f"<measure>{bar}</measure>" for bar in (
            note.format("", "start"), note.format(alter, "stop"), "", "")) + "</part></score-partwise>"))
    assert desk._loose_tie(tree, 0, 4) is loose
