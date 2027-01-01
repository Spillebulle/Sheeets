"""Editing a file of several printed parts that are drawn one after another
(`paper_desk`): each page is the page of a piece with that part alone."""

import copy
import json
import random
from xml.etree import ElementTree as ET

import pytest

from sheeets import edits, papers
from sheeets.server import desk, viewer
from test_papers import bars_of, marked, words
from walked import by_line

HOW = viewer.Print.of("page")


class Shelf:
    """A version as a device has it: the file, and where its pages begin."""

    def __init__(self, tree, name="v1"):
        self.id, self.text = name, ET.tostring(tree.getroot(), encoding="unicode")
        mine = ET.ElementTree(ET.fromstring(self.text))
        self.pages = HOW.pages(mine, self.title())
        self.laid = viewer.index_of(self.pages, mine)

    def source(self):
        return ET.ElementTree(ET.fromstring(self.text))

    def spans(self):
        return []

    def index(self, how):
        return self.laid

    def page(self, how, page):
        return None

    def title(self):
        return "Invented"


def write(part, measure, n=0, step="A", octave=4):
    return {"op": "pitch", "part": part, "measure": measure, "notes": [n], "step": step, "octave": octave}


def saved(shelf, ops):
    """The file as it is once these edits are saved, laid out as the viewer does."""
    tree = edits.begin(shelf.source())
    for op in ops:
        edits.apply(tree, op)
    return Shelf(edits.finish(tree), "v2")


def whole(work, shelf, ops):
    """Every page, one asked for after another."""
    first = work.preview(shelf, ops, 1)
    return [first, *(work.preview(shelf, ops, n) for n in range(2, first["pages"] + 1))]


def same_lines(a, b):
    return by_line(a) == by_line(b)


@pytest.fixture(scope="module")
def three():
    return Shelf(marked([60, 50, 9]))


def test_the_pages_are_those_of_play(three):
    work = desk.Desk()
    got = whole(work, three, [])
    assert len(got) == three.laid["pages"]
    for k, (one, svg) in enumerate(zip(got, three.pages)):
        assert one["page"] == k + 1 and one["whose"] == three.laid["whose"]
        assert papers.stamp_of(one["svg"]) == papers.stamp_of(svg)
        assert bars_of(one["svg"]) == bars_of(svg) and words(one["svg"]) == words(svg)
        assert one["starts"][k] == bars_of(svg)[0]
        part = f"P{one['whose'][k] + 1}"
        assert {bar["part"] for bar in one["bars"]} == {part}                # told of the part on the page, by its ids
        assert {bar["measure"] for bar in one["bars"]} == set(bars_of(svg))
        ids = [ev["id"] for bar in one["bars"] for ev in bar["events"]]
        assert ids and all(f'id="{i}"' in one["svg"] for i in ids)


def test_a_note_written_changes_its_own_page_and_no_other(three):
    work = desk.Desk()
    was = whole(work, three, [])
    ops = [write("P2", 30)]
    shown = work.preview(three, ops)
    k = shown["page"] - 1
    assert shown["whose"][k] == 1 and 30 in bars_of(shown["svg"]) and shown["select"] == ["n-1-30-0"]
    for n, one in enumerate(whole(work, three, ops)):
        assert one["starts"] == was[n]["starts"]
        assert same_lines(one["svg"], was[n]["svg"]) == (n != k)


@pytest.mark.parametrize("op", [
    {"op": "insert-bar", "measure": 20, "where": "after", "alone": ["P2"]},
    {"op": "insert-bar", "measure": 49, "where": "after", "alone": ["P2"]},
    {"op": "delete-bar", "measure": 20, "alone": ["P2"]},
    {"op": "delete-bar", "measure": 49, "alone": ["P2"]},
])
def test_a_bar_put_in_or_taken_out_of_one_part_is_on_no_other_s_pages(three, op):
    work, ops = desk.Desk(), [op]
    got, after = whole(work, three, ops), saved(three, ops)
    for k in range(3):
        mine = [one for one in got if one["whose"][one["page"] - 1] == k]
        theirs = [svg for svg, w in zip(after.pages, after.laid["whose"]) if w == k]
        assert [b for one in mine for b in bars_of(one["svg"])] == [b for svg in theirs for b in bars_of(svg)]


def test_the_numbers_told_are_each_part_s_own(three):
    shown = desk.Desk().preview(three, [{"op": "insert-bar", "measure": 3, "where": "after", "alone": ["P2"]}])
    sheets = shown["sheets"]
    assert [s["bars"] for s in sheets] == [60, 51, 9] and [s["staff"] for s in sheets] == [0, 1, 2]
    assert sheets[1]["origins"][:6] == [0, 1, 2, 3, None, 4] and sheets[0]["origins"][:6] == [0, 1, 2, 3, 4, 5]
    assert shown["printed"] == [["P1"], ["P2"], ["P3"]]
    for page in range(1, shown["pages"] + 1):       # and what a page says of its bars is of the part it is of
        one = desk.Desk().preview(three, [], page)
        own = one["sheets"][one["whose"][page - 1]]
        assert (one["measures"], one["origins"], one["numbers"]) == (own["bars"], own["origins"], own["numbers"])
    assert desk.Desk().preview(three, [], focus={"part": 1, "measure": 2})["whose"][:1] == [0]
    shown = desk.Desk().preview(three, [], focus={"part": 1, "measure": 2})
    assert shown["whose"][shown["page"] - 1] == 1
    assert desk.Desk().quick(three, [write("P3", 2)])["measures"] == 9


def test_a_movement_begun_in_one_part_is_told_on_its_pages_only(three):
    ops = [{"op": "movement", "measure": 4, "title": "Trio", "alone": ["P2"]}]
    told = {}
    for page in range(1, desk.Desk().preview(three, ops)["pages"] + 1):
        one = desk.Desk().preview(three, ops, page)
        told[one["whose"][page - 1]] = [(m["measure"], m["title"]) for m in one["front"]["movements"]]
    assert told == {0: [], 1: [(4, "Trio")], 2: []}


def test_the_bars_that_fill_a_part_up_stay_known(three):
    """A part's own last bar may be a plain rest, and a time signature goes on to the file's end."""
    tree = marked([12, 9])
    last = tree.getroot().findall("part")[1].findall("measure")[8]
    for note in last.findall("note")[1:]:
        last.remove(note)
    rest = last.find("note")
    rest.remove(rest.find("pitch"))
    ET.SubElement(rest, "rest", measure="yes")
    rest.find("duration").text = "4"
    for op in ({"op": "insert-bar", "measure": 8, "where": "after", "alone": ["P2"]}, {"op": "insert-bar", "measure": 11, "where": "after", "alone": ["P2"]},
               {"op": "insert-bar", "measure": 3, "where": "after", "alone": ["P1"]}, {"op": "time", "measure": 2, "beats": 3, "beat_type": 4, "alone": ["P2"]}):
        edits.apply(edits.begin(tree), op)
        ids = [bar.get("id") for bar in tree.getroot().iter("measure") if bar.get("id")]
        assert len(ids) == len(set(ids))
        bars = [len(part.findall("measure")) for part in tree.getroot().findall("part")]
        assert bars[0] == bars[1]
    assert [p.end for p in papers.groups(tree)] == [13, 11]


def line_of(shown, bar):
    lines = by_line(shown["svg"])
    at = max(k for k, (first, _y, _t) in enumerate(lines) if first <= bar)
    page = shown["page"] - 1
    return {"first": lines[at][0], "end": lines[at + 1][0] if at + 1 < len(lines) else shown["through"],
            "from": shown["starts"][page], "through": shown["through"], "was": 0, "frame": shown["frame"],
            "lines": [b for b, _y, _t in lines], "tops": [y for _b, y, _t in lines], "paper": shown.get("whose", [0] * 99)[page]}


def lone(shelf, k):
    """One printed part of it as a piece like any other."""
    tree = papers.each(shelf.source())[k][1]
    for mark in papers.ALONE:
        del tree.getroot().attrib[mark]
    return Shelf(edits.finish(tree), "alone")


def settled(shelf, part, bar):
    """What a press on a bar answers in its own frame, and the page drawn after all."""
    work, other = desk.Desk(), desk.Desk()
    shown = work.preview(shelf, [], focus={"part": part, "measure": bar})
    assert bar in bars_of(shown["svg"])
    ops, where = [write(part, bar, 1, "B", 4)], line_of(shown, bar)
    assert work.quick(shelf, ops)["bars"][0]["part"] == part
    line = work.line(shelf, ops, HOW, where)
    got = line["page"]
    if got.get("need") == "was":
        got = work.settle(shelf, ops, HOW, where)
    if got.get("need") == "plain":
        got = work.settle(shelf, ops, HOW, where, work.plain(shelf, ops, HOW, where))
    return line, got, other.preview(shelf, ops)


@pytest.mark.parametrize("k,bar", [(0, 2), (0, 40), (1, 2), (1, 30), (2, 1)])
def test_a_line_pressed_is_drawn_and_its_page_known_without_being_drawn(three, k, bar):
    """In the press's own frame, as for a piece of one part (`test_desk_settle`)."""
    line, got, drawn = settled(three, f"P{k + 1}", bar)
    _line, by_itself, _drawn = settled(lone(three, k), f"P{k + 1}", bar)
    assert f'id="n-{k}-{bar}-1"' in line["svg"]
    assert got.get("tops") == by_itself.get("tops") and got.get("need") == by_itself.get("need")
    if "tops" in got:
        assert got["tops"] == [y for _b, y, _t in by_line(drawn["svg"])]
    assert k == 2 or "tops" in got


def test_a_line_s_bars_are_told_as_the_whole_file_tells_them(three):
    work = desk.Desk()
    shown = work.preview(three, [], focus={"part": "P2", "measure": 30})
    ops = [{"op": "duration", "part": "P2", "measure": 30, "notes": [0], "type": "eighth"}]
    where = line_of(shown, 30)
    del where["was"]                    # (a page not known by its lines: the line says the bars itself)
    line = work.line(three, ops, HOW, where)
    told = {bar["id"]: bar for bar in desk.Desk().preview(three, ops)["bars"]}
    assert line["bars"] and all(json.dumps(bar) == json.dumps(told[bar["id"]]) for bar in line["bars"])


def test_saved_it_goes_on_where_it_was(three):
    work = desk.Desk()
    ops = [{"op": "insert-bar", "measure": 20, "where": "after", "alone": ["P2"]}] * 30
    whole(work, three, ops)
    got = whole(work, three, ops)
    fresh = work.renamed(work.kept(three.id, ops), "v2", was=three.id, ops=ops)
    after = Shelf(edits.finish(copy.deepcopy(fresh["tree"])), "v2")
    after.laid = three.laid             # a device has the index of the version before until it is sent the new one
    again = whole(work, after, [])
    assert [one["starts"] for one in again] == [one["starts"] for one in got] and again[0]["whose"] == got[0]["whose"]
    for a, b in zip(again, got):
        assert bars_of(a["svg"]) == bars_of(b["svg"])
    more = [write("P3", 2)]
    assert work.preview(after, more)["select"] == ["n-2-2-0"]


def test_a_part_that_begins_later_is_edited_from_its_own_first_bar():
    shelf = Shelf(marked([40, 20], leads=[0, 11]))
    work = desk.Desk()
    at = shelf.laid["whose"].index(1)
    shown = work.preview(shelf, [], at + 1)
    assert bars_of(shown["svg"]) == bars_of(shelf.pages[at]) == list(range(11, 31)) and shown["starts"][at] == 11
    assert same_lines(shown["svg"], shelf.pages[at])
    for bar in (11, 29):
        ops = [write("P2", bar)]
        page = work.preview(shelf, ops)
        assert page["page"] == at + 1 and same_lines(page["svg"], saved(shelf, ops).pages[at])
        line = work.line(shelf, ops, HOW, line_of(shown, bar))
        assert f'id="n-1-{bar}-0"' in line["svg"]


def test_an_edit_the_part_alone_cannot_take_is_drawn_from_the_whole_file(three):
    """Bars that only fill a part up are in the file and not in the part's own."""
    work = desk.Desk()
    ops = [write("P1", 3), {"op": "write", "part": "P3", "measure": 12, "staff": 1, "layer": 1, "onset": "0", "type": "quarter",
                            "dots": 0, "step": "C", "octave": 5}]
    got = whole(work, three, ops)
    after = saved(three, ops)
    assert after.laid["sheets"][2]["bars"] == 13
    assert [b for one in got if one["whose"][one["page"] - 1] == 2 for b in bars_of(one["svg"])] == list(range(13))


def test_two_staves_of_one_system_are_edited_on_their_page():
    shelf = Shelf(marked([12, 12, 8], groups=[["P1", "P2"], ["P3"]]))
    work = desk.Desk()
    shown = work.preview(shelf, [write("P2", 4)])
    assert shown["page"] == 1 and shown["select"] == ["n-1-4-0"]
    assert {bar["part"] for bar in shown["bars"]} == {"P1", "P2"}


def test_an_ordinary_piece_is_told_nothing_of_it():
    from test_breaks import Shelf as One, part
    shown = desk.Desk().preview(One(part(20, {6, 12}, played={0, 3}), HOW), [])
    assert not {"whose", "sheets"} & set(shown)


def a_press(rng, tree):
    """An edit of one printed part, as the app sends it."""
    found = papers.groups(tree)
    paper = rng.choice(found)
    part, bar = paper.parts[0], rng.randrange(paper.first, paper.end)
    kind = rng.choice(["pitch", "pitch", "rest", "text", "insert-bar", "insert-bar", "delete-bar", "break", "time", "front"])
    if kind == "pitch":
        return write(part, bar, 0, rng.choice("CDEFG"), rng.choice([4, 5]))
    if kind == "rest":
        return {"op": "rest", "part": part, "measure": bar, "notes": [0]}
    if kind == "text":
        return {"op": "text", "part": part, "measure": bar, "kind": "words", "text": "dolce"}
    if kind == "front":
        return {"op": "front", "field": "composer", "text": f"Nobody {rng.random()}"}
    if kind == "delete-bar" and paper.end - paper.first < 4:
        kind = "insert-bar"
    return {"op": kind, "measure": bar, "alone": [part], **{
        "insert-bar": {"where": "after"}, "delete-bar": {}, "break": {"kind": rng.choice(["line", "page"])},
        "time": {"beats": rng.choice([3, 4]), "beat_type": 4}}[kind]}


@pytest.mark.parametrize("seed,own", [(1, True), (2, True), (3, False), (4, False)])
def test_presses_undos_and_saves_at_random_lose_no_bar_of_any_part(seed, own):
    """A device's desk (`own`, `boot.saved`) and the server's."""
    rng = random.Random(seed)
    first = Shelf(marked([34, 21, 9], seed=seed, leads=[0, 4, 0]))
    work, shelf, ops, kinds = desk.Desk(keep=12), first, [], set()
    for step in range(40):
        dice = rng.random()
        if dice < 0.15 and ops:
            ops = ops[:-rng.randint(1, min(3, len(ops)))]
        elif dice < 0.25 and ops:
            state = work.replay(shelf, ops)
            fresh = work.renamed(state, f"v{step}", own=own, was=shelf.id, ops=ops)
            shelf = Saved(f"v{step}", fresh["tree"], first.laid)
            ops = []
        else:
            tree = work.replay(shelf, ops)["tree"]
            op = a_press(rng, tree)
            try:
                edits.apply(desk.copied(tree), op)
            except edits.Refused:
                continue
            kinds.add(op["op"])
            ops = [*ops, op]
            shown = work.preview(shelf, ops)
            named = op.get("alone") or [op.get("part")]
            if named[0]:
                assert named[0] in shown["sheets"][shown["whose"][shown["page"] - 1]]["parts"]
                at = min(op["measure"], papers.groups(work.replay(shelf, ops)["tree"])[shown["whose"][shown["page"] - 1]].end - 1)
                assert at in bars_of(shown["svg"])
        if rng.random() < 0.3:
            work.ready(shelf.id, ops)
        if step % 4 == 0:
            whole(work, shelf, ops)                     # (where a page begins is known once the one before it is drawn)
            pages = whole(work, shelf, ops)
            tree = work.replay(shelf, ops)["tree"]
            for k, paper in enumerate(papers.groups(tree)):
                drawn = [b for one in pages if one["whose"][one["page"] - 1] == k for b in bars_of(one["svg"])]
                assert drawn == list(range(paper.first, paper.end)), (step, k, ops)
            bars = {bar["id"]: bar for one in pages for bar in one["bars"]}
            every = {bar["id"]: bar for bar in edits.model(tree, set(bars), {})}
            assert json.dumps([every[i] for i in sorted(bars)]) == json.dumps([bars[i] for i in sorted(bars)])
    assert len(kinds) > 5


class Saved(Shelf):
    """A version saved on the device, which has the index of the one before."""

    def __init__(self, name, tree, laid):
        self.id, self.tree, self.laid = name, tree, laid

    def source(self):
        return edits.finish(desk.copied(self.tree))
