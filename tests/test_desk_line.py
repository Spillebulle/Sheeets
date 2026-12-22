"""The line pressed, drawn before its page (`Desk.line`, 2026-12-22): where the
page keeps its lines it is the page's own line, unit for unit but for how far
down it stands, and the bars told with it are the page's."""

import random
import re

import pytest
from xml.etree import ElementTree as ET

from sheeets import blank, edits
from sheeets.server import desk, one_page, viewer
from test_desk_quick import a_press

VIEW = {"profile": "s2100x3350"}
STEPS = "CDEFGAB"


def a_piece(instruments: list[dict], bars: int = 40) -> ET.ElementTree:
    """An invented piece with ties, slurs and hairpins over barlines, a
    tuplet, a key and a time changed, a repeat, two voices and a rest of
    several bars."""
    tree = edits.begin(blank.piece({"title": "A made-up piece", "bars": bars, "instruments": instruments}))
    parts = [(p.get("id"), max([int(n.text) for n in p.iter("staves")] or [1])) for p in tree.getroot().findall("part")]

    def do(**op) -> None:
        edits.apply(tree, op)
    for part, staves in parts:
        for m in range(bars):
            if 20 <= m < 24:
                continue
            for staff in range(1, staves + 1):
                for k in range(4 if m % 3 else 8):
                    do(op="write", part=part, measure=m, staff=staff, layer=1, onset=str(k if m % 3 else f"{k}/2"),
                       type="quarter" if m % 3 else "eighth", dots=0, step=STEPS[(m + k) % 7],
                       octave=5 if staff == 1 else 3)
        for m in range(2, bars - 2, 5):
            if 18 <= m < 25:
                continue
            last = 3 if m % 3 else 7
            do(op="pitch", part=part, measure=m + 1, notes=[0], step=STEPS[(m + last) % 7], octave=5)
            do(op="tie", part=part, measure=m, notes=[last], on=True)
            do(op="slur", part=part, measure=m, note=1, to_measure=m + 1, to_note=1)
            do(op="line", kind="crescendo", part=part, measure=m, note=0, to_measure=m + 1, to_note=2)
        do(op="divide", part=part, measure=4, note=0, actual=3, normal=2)
        do(op="write", part=part, measure=7, staff=1, layer=2, onset="0", type="half", dots=0, step="F", octave=4)
    do(op="key", part=parts[0][0], measure=10, fifths=2)
    do(op="time", part=parts[0][0], measure=30, beats=3, beat_type=4)
    do(op="multi-rest", part=parts[0][0], measure=20, to_measure=23)
    return edits.finish(tree)


class Shelf:
    id = "line-v1"

    def __init__(self, tree: ET.ElementTree, view: dict = VIEW) -> None:
        self.music = ET.tostring(tree.getroot(), encoding="unicode")
        self.view = view
        self.how = viewer.Print.of(**view)
        self.laid = viewer.index_of(self.how.pages(self.source(), self.title()), self.source())

    def source(self):
        return ET.ElementTree(ET.fromstring(self.music))

    def spans(self):
        return []

    def title(self):
        return "A made-up piece"

    @property
    def indexes(self):
        return {self.how: self.laid}

    def index(self, _how):
        return self.laid

    def page(self, _how, _page):
        return None


def lines(svg: str) -> list[int]:
    """The bar each line of a page begins with."""
    starts = [m.start() for m in one_page._SYSTEM.finditer(svg)]
    return [int(one_page._BAR.search(svg, at).group(1)) for at in starts]


def bars_of(svg: str) -> list[str]:
    out = []
    for m in one_page._MEASURE_AT.finditer(svg):
        depth = 1
        for tag in one_page._GROUP.finditer(svg, m.end()):
            depth += -1 if tag.group(1) else 0 if tag.group(2) else 1
            if not depth:
                out.append(svg[m.start():tag.end()])
                break
    return out


def alike(a: str, b: str) -> bool:
    """The same drawing, but that a slur or tie may bend a unit (a tenth of a
    pixel of a page 2,100 wide) otherwise: the engraver rounds its bends by
    how far down the page they are."""
    a, b = (text.replace('<g class="keySig" /> ', "") for text in (a, b))        # nothing to see
    if a == b:
        return True
    curve = re.compile(r'(?<=<path d=")M [-\d. ]+C [-\d. C]+(?=")')
    x, y = curve.findall(a), curve.findall(b)
    return curve.sub("", a) == curve.sub("", b) and len(x) == len(y) and all(
        len(p) == len(q) and all(m == n or (m not in "MC" and n not in "MC" and abs(float(m) - float(n)) <= 1) for m, n in zip(p, q))
        for p, q in ((c.split(), d.split()) for c, d in zip(x, y)))


def as_drawn(bars: list[str], name: str) -> str:
    """Bars with the names the engraver makes up left out, and every place
    counted from the first line of the first staff."""
    text = " ".join(bars).replace(name, "X")
    text = re.sub(r'\bid="(?!m-|n-)[^"]*"', "", text)
    text = re.sub(r"\bid-[a-z0-9]+(?= spanning)|(?<=MilestoneEnd )[a-z0-9]+", "", text)
    top = float(re.search(r'class="staff"[^>]*>\s*<path d="M-?\d+ (-?\d+) L', text).group(1))

    def down(value: str) -> str:
        return f"{float(value) - top:.1f}"

    def path(met: re.Match) -> str:
        if met.group(2) or re.search("[a-z]", met.group(1)):
            return met.group(0)             # an outline in units of its own, placed by its transform
        out, k = [], 0
        for token in re.findall(r"-?[\d.]+|[A-Z]", met.group(1)):
            out.append(token if token.isalpha() or not k % 2 else down(token))
            k = 0 if token.isalpha() else k + 1
        return 'd="' + " ".join(out) + '"'
    text = re.sub(r'\b(y|cy|y1|y2)="(-?[\d.]+)"', lambda m: f'{m.group(1)}="{down(m.group(2))}"', text)
    text = re.sub(r"translate\((-?[\d.]+)[,\s]+(-?[\d.]+)\)", lambda m: f"translate({m.group(1)}, {down(m.group(2))})", text)
    text = re.sub(r'(?<!i)\bd="([^"]*)"((?: style="[^"]*")? transform)?', path, text)
    text = re.sub(r'points="([^"]*)"', lambda m: 'points="' + " ".join(
        down(v) if k % 2 else v for k, v in enumerate(re.split(r"[\s,]+", m.group(1).strip()))) + '"', text)
    text = re.sub(r'data-span="([^"]*)"', lambda m: 'data-span="' + " ".join(down(v) for v in m.group(1).split()) + '"', text)
    return re.sub(r"\s+", " ", text)


ONE = [{"name": "Vibraphone", "clefs": ["treble"]}]
DRUMS = [{"name": "Vibraphone", "clefs": ["treble"]}, {"name": "Snare drum", "clefs": ["percussion"], "lines": 1}]


def presses(shelf: Shelf, seed: int, count: int):
    """Presses at random, one to three on the page as it was: what `line` answers, and the page drawn whole."""
    rng, work = random.Random(seed), desk.Desk(keep=40)
    how, pages = shelf.how, max(box[0] for box in shelf.laid["boxes"])
    done = 0
    while done < count:
        ops: list[dict] = []
        shown = work.preview(shelf, ops, rng.randint(1, pages), None, shelf.view)
        for _ in range(rng.randint(1, 3)):
            begins, through = shown["starts"][shown["page"] - 1], shown["through"]
            press = a_press(rng, work.replay(shelf, ops)["tree"])
            m = press[0]["measure"]
            if not begins <= m < through:
                continue
            on = [b for b in lines(shown["svg"]) if b <= m][-1:]
            if not on:
                break
            after = [b for b in lines(shown["svg"]) if b > m][:1] or [through]
            where = {"first": on[0], "end": after[0], "from": begins, "through": through}
            try:
                got = work.line(shelf, [*ops, *press], how, where)
                full = work.preview(shelf, [*ops, *press], None, {"part": 0, "measure": m}, shelf.view)
            except desk.Stopped:
                assert work.kept(shelf.id, [*ops, *press]) is None
                continue
            ops = [*ops, *press]
            done += 1
            yield press, where, got, full
            shown = full


# (the staves of several parts are spread over a page filled to its foot, and stand further apart there than
# in a line drawn alone: the app then waits for the page, `line.ts`; so on an ordinary page.  A score of
# pitched parts is not here: its lines after the first come 28 units of 21,000 other, a pixel, in their first bar)
@pytest.mark.parametrize("instruments,view,seed,least", [
    (ONE, VIEW, 1, 30), (ONE, VIEW, 2, 30), (ONE, VIEW, 3, 30),
    (DRUMS, {"profile": "page"}, 4, 15)])
def test_the_line_drawn_alone_is_the_page_s_own_where_the_page_keeps_its_lines(instruments, view, seed, least):
    shelf, same, other, none = Shelf(a_piece(instruments), view), 0, 0, 0
    for press, where, got, full in presses(shelf, seed, 60):
        if got is None:
            none += 1
            continue
        starts = [*lines(full["svg"]), full["through"]]
        if where["first"] not in starts or starts[starts.index(where["first"]) + 1] != where["end"]:
            other += 1                      # the engraver broke the lines again: the page will show it
            continue
        name = re.search(r'<svg[^>]*\sid="([^"]+)"', full["svg"]).group(1)
        its = [b for b in bars_of(full["svg"]) if where["first"] <= int(one_page._BAR.search(b).group(1)) < where["end"]]
        assert alike(as_drawn(bars_of(got["svg"]), got["id"]), as_drawn(its, name)), press
        same += 1
        told = {bar["id"]: bar for bar in full["bars"]}
        for bar in got["bars"]:
            if bar["id"] in told:               # (not the later bars of a rest drawn as one)
                assert bar == told[bar["id"]], press
    print(same, other, none)
    assert same >= least


def test_the_line_is_none_where_it_cannot_be_drawn_alone():
    shelf, work = Shelf(a_piece(ONE)), desk.Desk()
    shown = work.preview(shelf, [], 1, None, VIEW)
    first, end = lines(shown["svg"])[:2]
    where = {"first": first, "end": end, "from": 0, "through": shown["through"]}
    how, at = shelf.how, {"part": "P1", "measure": first}
    assert work.line(shelf, [{"op": "move", "notes": [0], "steps": 1, **at}], how, where)
    for op in ({"op": "clef", "sign": "F", "line": 4, **at}, {"op": "insert-bar", **at},
               {"op": "move", "notes": [0], "steps": 1, "part": "P1", "measure": end},
               {"op": "move", "notes": [99], "steps": 1, **at}):
        assert work.line(shelf, [op], how, where) is None


def test_a_line_keeps_nothing_and_leaves_the_piece_as_it_was():
    shelf, work = Shelf(a_piece(ONE)), desk.Desk()
    shown = work.preview(shelf, [], 1, None, VIEW)
    before, held = ET.tostring(work.replay(shelf, [])["tree"].getroot()), list(work.held)
    first, end = lines(shown["svg"])[:2]
    ops = [{"op": "write", "part": "P1", "measure": first, "staff": 1, "layer": 1, "onset": "0", "type": "half",
            "dots": 0, "step": "A", "octave": 5}]
    work.line(shelf, ops, shelf.how, {"first": first, "end": end, "from": 0, "through": shown["through"]})
    assert ET.tostring(work.replay(shelf, [])["tree"].getroot()) == before and list(work.held) == held
