"""A save on the device's desk (`Desk.renamed` with `own`, `boot.saved`):
the state's own file becomes the saved version's, marked again where it
lies, its copy made ahead and what is read off the music go with it, and the
file is written out only when it is read from the start again.  Before, a
save copied the 1,313-bar stress part twice and wrote it out, 185 ms a
worker in node Pyodide (1.0-1.6 s on the owner's tablet), and the press after
it copied it again and counted it again: 72 ms against 43 for its `quick`,
230 against 181 for its page.  After: 4 ms a save, and the press after it
42 and 181 (2026-12-11).  What it must not change is any answer."""

import random

import pytest
from xml.etree import ElementTree as ET

from sheeets import edits
from sheeets.server import desk
from test_desk_quick import a_press, written

SPANS = [{"page": 1, "first_measure": 0, "measures": 3}, {"page": 2, "first_measure": 3, "measures": 3}]


class Saved:
    """A version as a server gives it: its file, written out."""

    def __init__(self, version: str, music: str, spans: list) -> None:
        self.id, self.music, self._spans = version, music, spans

    def source(self):
        return ET.ElementTree(ET.fromstring(self.music))

    def spans(self):
        return self._spans

    def title(self):
        return "A made-up piece"


class Kept(Saved):
    """A version saved on the device: its file is the state's, written out
    only if it is read from the start (as `boot.Shelf`)."""

    def __init__(self, version: str, tree: ET.ElementTree, spans: list) -> None:
        super().__init__(version, "", spans)
        self.tree, self.read = tree, 0

    def source(self):
        self.read += 1
        return ET.ElementTree(ET.fromstring(written_out(self.tree)))


def written_out(tree: ET.ElementTree) -> str:
    return ET.tostring(edits.finish(desk.copied(tree)).getroot(), encoding="unicode")


def told(work: desk.Desk, shelf, ops: list[dict]):
    try:
        return work.quick(shelf, ops)
    except desk.Stopped as stopped:
        return {"refused": str(stopped), "op": stopped.op}


def as_it_stands(work: desk.Desk, shelf, ops: list[dict]) -> dict:
    """Everything the editor is told of the file, but the drawn page."""
    state = work.replay(shelf, ops)
    tree = state["tree"]
    parts = [p.get("id") for p in tree.getroot().findall("part")]
    return {"file": ET.tostring(tree.getroot()), "flags": desk.flagged(state), "counted": desk.counted(state),
            "whole": work.whole(shelf, state, parts),
            "context": {p: desk._part_context(state, p) for p in parts}}


@pytest.mark.parametrize("seed", [20261211, 5, 77, 1313])
def test_presses_and_saves_on_the_device_tell_what_a_server_with_each_saved_file_tells(seed):
    """Eighty presses at random, a save every few, an undo now and then,
    and after each the device's desk, a server's (which copies on a save)
    and a desk given only the saved file tell the same: what a press
    changed, the file, its flags (and a full count of them), its bars and
    pages, which voice is which.  Half the saves lose the new version's
    first state, as one kept long enough would, so its file is read from
    the start.  Every desk keeps all it has made: what a press is told
    depends on the longest run of its edits kept, which is not the save's."""
    rng = random.Random(seed)
    music = ET.tostring(written().getroot(), encoding="unicode")
    device, server = desk.Desk(keep=10_000), desk.Desk(keep=10_000)
    here, there = Saved("v0", music, SPANS), Saved("v0", music, SPANS)
    cold = (desk.Desk(keep=10_000), Saved("v0", music, SPANS))
    ops: list[dict] = []
    saves = read = 0
    for k in range(80):
        roll = rng.random()
        if roll < 0.15 and ops:
            ops = ops[:rng.randint(0, len(ops) - 1)]            # undone
        elif roll < 0.2:
            ops = [*ops, {"op": rng.choice(["insert-bar", "delete-bar"]), "part": "P1",
                          "measure": rng.randint(0, 4)}]
        else:
            ops = [*ops, *a_press(rng, device.replay(here, ops)["tree"])]
        answers = [told(device, here, ops), told(server, there, ops), told(*cold, ops)]
        assert answers[0] == answers[1] == answers[2]
        if answers[0] is not None and "refused" in answers[0]:
            ops = ops[:answers[0]["op"]]
            continue
        stands = as_it_stands(device, here, ops)
        assert stands == as_it_stands(server, there, ops) == as_it_stands(*cold, ops)
        assert stands["flags"] == edits.flags(device.replay(here, ops)["tree"])
        if rng.random() < 0.8:
            state = device.replay(here, ops)                    # `ready_for`, as after every press
            desk.shared(state, device.get(state.get("parent", "")))
            desk.copy_ahead(state)
            assert as_it_stands(device, here, ops) == stands
        if rng.random() < 0.25:
            saves, version = saves + 1, f"v{k + 1}"
            state = device.replay(here, ops)
            read += getattr(here, "read", 0)
            fresh = device.renamed(state, version, own=True)
            assert as_it_stands(device, here, ops) == stands    # the old state is as it was
            here = Kept(version, fresh["tree"], fresh["spans"])
            if rng.random() < 0.5:
                device.held.pop(device.keys(version, [])[0])
            state = server.replay(there, ops)
            there = Saved(version, written_out(state["tree"]), server.renamed(state, version)["spans"])
            done = cold[0].replay(cold[1], ops)
            cold = (desk.Desk(keep=10_000), Saved(version, written_out(done["tree"]),
                                                  edits.spans(cold[1].spans(), done["tree"])))
            assert written_out(here.tree) == there.music == cold[1].music
            ops = []
    print(saves, read + getattr(here, "read", 0))
    assert saves >= 6 and read + getattr(here, "read", 0) >= 2


def test_a_save_carries_the_copy_made_ahead_marked_as_the_new_version():
    music = ET.tostring(written().getroot(), encoding="unicode")
    work, shelf = desk.Desk(), Saved("v0", music, SPANS)
    ops = [{"op": "insert-bar", "part": "P1", "measure": 1},
           {"op": "move", "part": "P1", "measure": 3, "notes": [0], "steps": 1}]
    state = work.replay(shelf, ops)
    desk.copy_ahead(state)
    fresh = work.renamed(state, "v1", own=True)
    assert fresh["spare"] is not fresh["tree"] and "spare" not in state
    assert ET.tostring(fresh["spare"].getroot()) == ET.tostring(fresh["tree"].getroot())
    cold = edits.begin(ET.ElementTree(ET.fromstring(written_out(fresh["tree"]))))
    assert ET.tostring(fresh["tree"].getroot()) == ET.tostring(cold.getroot())
    assert desk.counted(fresh) == list(range(7))
