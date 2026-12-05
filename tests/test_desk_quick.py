"""A press answered before its page is drawn (`desk.Desk.quick`): the editor
is told only the bars the edit changed, so every other bar has to be read
exactly as it was, and the bars that do not add up have to be the ones a
full count finds."""

import random

import pytest
from xml.etree import ElementTree as ET

from sheeets import blank, edits
from sheeets.server import desk

STEPS = "CDEFGAB"


def written() -> ET.ElementTree:
    """An invented piece: a vibraphone, a snare drum on one line and a piano,
    with notes in every bar, ties and slurs over barlines and a hairpin."""
    tree = edits.begin(blank.piece({"title": "A made-up piece", "bars": 6, "instruments": [
        {"name": "Vibraphone", "clefs": ["treble"]},
        {"name": "Snare drum", "clefs": ["percussion"], "lines": 1},
        {"name": "Piano", "clefs": ["treble", "bass"]}]}))
    for part, staves in (("P1", 1), ("P2", 1), ("P3", 2)):
        for m in range(6):
            for staff in range(1, staves + 1):
                for k in range(4):
                    edits.apply(tree, {"op": "write", "part": part, "measure": m, "staff": staff, "layer": 1,
                                       "onset": str(k), "type": "quarter", "dots": 0,
                                       "step": STEPS[(m + k) % 7], "octave": 4 if staff == 1 else 3})
    edits.apply(tree, {"op": "pitch", "part": "P1", "measure": 2, "notes": [0], "step": "G", "octave": 4})
    edits.apply(tree, {"op": "tie", "part": "P1", "measure": 1, "notes": [3], "on": True})
    edits.apply(tree, {"op": "slur", "part": "P1", "measure": 2, "note": 2, "to_measure": 3, "to_note": 1})
    edits.apply(tree, {"op": "line", "kind": "crescendo", "part": "P3", "measure": 3, "note": 0,
                       "to_measure": 4, "to_note": 2})
    return edits.finish(tree)


class Shelf:
    id = "quick-v1"

    def __init__(self, tree: ET.ElementTree) -> None:
        self.music = ET.tostring(tree.getroot(), encoding="unicode")

    def source(self):
        return ET.ElementTree(ET.fromstring(self.music))

    def spans(self):
        return []

    def title(self):
        return "A made-up piece"


def differs(a: dict, b: dict) -> list:
    """Where two bars as the editor has them differ, to read in a failure."""
    out = [k for k in a if k != "events" and a[k] != b.get(k)]
    for x, y in zip(a["events"], b["events"]):
        out += [(x["i"], k, x[k], y.get(k)) for k in x if x[k] != y.get(k)]
    return out


def a_press(rng: random.Random, tree: ET.ElementTree) -> list[dict]:
    """One of the quick edits, at a note of the file as it stands."""
    bars = [b for b in edits.model(tree) if b["events"]]
    bar = rng.choice(bars)
    ev = rng.choice(bar["events"])
    at = {"part": bar["part"], "measure": bar["measure"]}
    i, last = ev["i"], len(bar["events"]) - 1
    choices = [
        {"op": "move", "notes": [i], "steps": rng.choice([-3, -1, 1, 2])},
        {"op": "pitch", "notes": [i], "step": rng.choice(STEPS), "octave": 4},
        {"op": "note", "notes": [i], "step": rng.choice(STEPS), "octave": 5},
        {"op": "rest", "notes": [i]},
        {"op": "duration", "notes": [i], "type": rng.choice(["eighth", "half", "quarter"])},
        {"op": "head", "notes": [i], "head": rng.choice(["x", "triangle", "normal"])},
        {"op": "tie", "notes": [i], "on": rng.random() < 0.7},
        {"op": "tremolo", "notes": [i], "strokes": rng.choice([0, 1, 3])},
        {"op": "accidental", "notes": [i], "alter": rng.choice([-1, 0, 1])},
        {"op": "fermata", "notes": [i], "on": True},
        {"op": "delete", "notes": [i]},
        {"op": "insert", "after": rng.randint(-1, last), "step": rng.choice(STEPS), "octave": 4},
        {"op": "insert", "after": i, "chord": True, "step": "G", "octave": 4},
        {"op": "write", "staff": ev["staff"], "layer": rng.choice([1, 1, 2]), "onset": rng.choice(["0", "1/2", "2", "3"]),
         "type": rng.choice(["eighth", "quarter", "16th"]), "dots": rng.choice([0, 0, 1]), "step": rng.choice(STEPS), "octave": 4},
        {"op": "write", "staff": ev["staff"], "layer": 1, "onset": "1", "type": "quarter", "dots": 0, "rest": True},
        {"op": "length", "note": i, "type": rng.choice(["eighth", "half", "quarter"]), "dots": 0},
        {"op": "tuplet", "notes": [i], "actual": 3, "normal": 2},
        {"op": "divide", "note": i, "actual": 3, "normal": 2},
        {"op": "mark", "notes": [i], "mark": rng.choice(["accent", "staccato"]), "on": True},
        {"op": "sticking", "note": i, "text": "R"},
        {"op": "grace", "note": i, "step": "A", "octave": 4, "slash": True},
        {"op": "clear", "measure": bar["measure"], "to_measure": min(bar["measure"] + 1, 5)},
    ]
    return [{**at, **rng.choice(choices)}]


@pytest.mark.parametrize("seed", [20261205, 7, 1999, 31, 4242])
def test_a_quick_press_tells_every_bar_it_changed_and_no_other_changed(seed):
    """Three hundred presses at random over a vibraphone, a one-line drum and
    a piano: every bar not told was read as before, every bar told is as the
    full answer has it, and the flags are a full count's.  Without the ends
    of slurs and ties in `desk._frame_of` a note written over the end of a
    slur left the bar it began in as it was (seed 20261205), and without the
    part-wide count a rest written two bars before a tie to nothing took the
    tie away unannounced (seed 1999)."""
    rng = random.Random(seed)
    shelf, work = Shelf(written()), desk.Desk(keep=6)
    ops, quick, slow = [], 0, 0
    before = edits.model(work.replay(shelf, [])["tree"])
    desk.flagged(work.replay(shelf, []))
    for _ in range(300):
        press = a_press(rng, work.replay(shelf, ops)["tree"])
        try:
            got = work.quick(shelf, [*ops, *press])
        except desk.Stopped:
            continue
        ops = [*ops, *press]
        state = work.replay(shelf, ops)
        after = edits.model(state["tree"])
        assert desk.flagged(state) == edits.flags(state["tree"]), press
        if got is None:
            slow += 1
        else:
            quick += 1
            told = {b["id"]: b for b in got["bars"]}
            for one, was in zip(after, before):
                if one["id"] in told:
                    assert told[one["id"]] == one, press
                else:
                    assert one == was, (press, one["id"], differs(one, was))
            assert got["flags"] == edits.flags(state["tree"]) and got["measures"] == len(edits.origins(state["tree"]))
        before = after
    assert quick > 150 and slow < quick


def test_an_edit_that_changes_how_other_bars_are_read_is_not_quick():
    """A note in a second voice where the part had one makes every bar's
    voices read anew, and a key changes every bar after it."""
    shelf, work = Shelf(written()), desk.Desk()
    assert work.quick(shelf, [{"op": "key", "part": "P1", "measure": 2, "fifths": 2}]) is None
    second = {"op": "write", "part": "P1", "measure": 0, "staff": 1, "layer": 2, "onset": "0",
              "type": "quarter", "dots": 0, "step": "C", "octave": 4}
    assert work.quick(shelf, [second]) is None
    one_more = {**second, "measure": 1}
    assert work.quick(shelf, [second, one_more]) is not None


def test_a_quick_answer_is_the_full_answer_for_the_bars_it_tells():
    shelf, work = Shelf(written()), desk.Desk()
    press = [{"op": "move", "part": "P2", "measure": 3, "notes": [1], "steps": 1}]
    got = work.quick(shelf, press)
    assert [b["id"] for b in got["bars"]] == ["m-1-3"]
    full = edits.model(work.replay(shelf, press)["tree"], {"m-1-3"})
    assert got["bars"] == full and got["select"] == ["n-1-3-1"]
