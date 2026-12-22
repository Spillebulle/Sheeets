"""The page after a press known without its being drawn (`Desk.settle`,
2026-12-22): where it says how the page stands, that is the page drawn whole,
line for line and unit for unit; where it cannot be certain it says so."""

import json
import random
from xml.etree import ElementTree as ET

import pytest

from sheeets import edits
from sheeets.server import desk
from test_desk_line import DRUMS, ONE, VIEW, Shelf, a_piece, alike, as_drawn, bars_of
from test_desk_quick import a_press
from session_walk import Works, walk as session
from walked import apart, by_line, differs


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


def walk(shelf, seed: int, count: int, framed: bool = True, press_of=a_press) -> dict:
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
    (ONE, VIEW, 15, 0, False)])
def test_a_page_settled_is_the_page_drawn_whole(instruments, view, seed, least, framed):
    shelf = Shelf(a_piece(instruments, 60), view)
    count = walk(shelf, seed, 60, framed)
    print(count)
    assert count["settled"] >= least and (framed or not count["settled"])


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


def a_sparse_piece(bars: int = 60) -> ET.ElementTree:
    """Mostly bars of rest: its lines keep their bars when every bar is drawn wider."""
    def note(step: str, kind: str, length: int) -> str:
        return (f"<note><pitch><step>{step}</step><octave>3</octave></pitch><duration>{length}</duration><voice>1</voice>"
                f"<type>{kind}</type></note>")
    head = ("<attributes><divisions>4</divisions><key><fifths>0</fifths></key><time><beats>4</beats><beat-type>4</beat-type></time>"
            "<clef><sign>F</sign><line>4</line></clef></attributes>")
    rest = '<note><rest measure="yes"/><duration>16</duration><voice>1</voice></note>'
    held = [note("C", "half", 8) + note("G", "half", 8) if m % 5 == 1 else "".join(note(step, "eighth", 2) for step in "CGCGCGCG")
            if m % 7 == 3 else rest for m in range(bars)]
    return ET.ElementTree(ET.fromstring(
        '<score-partwise version="4.0"><part-list><score-part id="P1"><part-name>Timpani</part-name></score-part></part-list><part id="P1">'
        + "".join(f'<measure number="{m + 1}">{"" if m else head}{bar}</measure>' for m, bar in enumerate(held)) + "</part></score-partwise>"))


def test_a_page_that_does_not_say_how_it_was_laid_out_is_not_told_from():
    """A page drawn by a server that does not say how (0.8.1), with a bar worked on that does not add up: every bar
    of it is drawn wider.  Saved, no bar is marked as worked on, and the page's layout was worked out from that: the
    next page was told with the bars of five lines as wide as they had been, where a drawing has them narrower (on a real
    part 4,537 for 4,991, 2026-12-22)."""
    shelf = Shelf(a_sparse_piece())
    here, there = Works(shelf), Works(shelf, own=False)
    worked = [{"op": "duration", "part": "P1", "measure": 0, "notes": [0], "type": "eighth"}]
    press = [{"op": "fermata", "part": "P1", "measure": 8, "notes": [0], "on": True}]
    shown = there.draws(shelf.id, worked, 0)
    here.saved(shelf.id, worked, "saved")
    was, now = by_line(shown["svg"]), by_line(here.would_draw("saved", press, 0)["svg"])
    assert [x[:2] for x in was] == [x[:2] for x in now] and not alike(was[0][2], now[0][2])    # (the same lines, other widths)
    lines = [bar for bar, _y, _t in was]
    at = max(k for k, bar in enumerate(lines) if bar <= 8)
    where = {"first": lines[at], "end": lines[at + 1], "from": 0, "through": shown["through"], "was": 0, "frame": None,
             "lines": lines, "tops": [y for _bar, y, _t in was]}
    lies = here.lies["saved"]
    here.desk.quick(lies, press)
    here.desk.line(lies, press, shelf.how, where)
    assert here.desk.settle(lies, press, shelf.how, where) == {"need": "page"}
    # (said how, it is known to be drawn otherwise now)
    assert here.desk.settle(lies, press, shelf.how, {**where, "frame": shown["frame"]}) == {"need": "page"}


@pytest.mark.parametrize("piece, seed, least", [(lambda: a_piece(ONE, 60), 1, 8), (a_sparse_piece, 3, 8)], ids=["one", "sparse"])
def test_pages_told_in_a_session_with_saves_undos_and_a_server_are_the_pages_drawn(piece, seed, least):
    count, wrong = session(Shelf(piece()), seed, 40, a_press)
    print(count)
    assert not wrong and count["told"] >= least and count["told, counted from a version saved"]
