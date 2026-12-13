"""The editor's desk: the same code on the server and on a device."""

import json
import sys
from pathlib import Path
from xml.etree import ElementTree as ET

import pytest

from sheeets import edits
from sheeets.server import desk, render

ROOT = Path(__file__).resolve().parent.parent

BAR = ("<note><pitch><step>C</step><octave>5</octave></pitch><duration>4</duration><voice>1</voice>"
       "<type>whole</type></note>")
MUSIC = ("<score-partwise><part-list><score-part id='P1'><part-name>Oboe</part-name></score-part></part-list>"
         "<part id='P1'><measure number='1'><attributes><divisions>1</divisions><time><beats>4</beats>"
         "<beat-type>4</beat-type></time></attributes>" + BAR + "</measure>"
         + "".join(f"<measure number='{n}'>{BAR}</measure>" for n in range(2, 9)) + "</part></score-partwise>")


class Shelf:
    id = "v1"
    read = 0

    def source(self):
        self.read += 1
        return ET.ElementTree(ET.fromstring(MUSIC))


def move(measure, steps=1):
    return {"op": "move", "part": "P1", "measure": measure, "notes": [0], "steps": steps}


def steps_of(state):
    return [m.findtext("note/pitch/step") for m in state["tree"].getroot().iter("measure")]


def test_a_press_of_several_edits_goes_on_from_what_is_kept():
    """A press on notes of three bars is three edits; only the list one
    shorter used to be looked for, so such a press replayed all of them."""
    work, shelf = desk.Desk(), Shelf()
    work.replay(shelf, [move(0)])
    state = work.replay(shelf, [move(0), move(1), move(2)])
    assert shelf.read == 1 and steps_of(state)[:4] == ["D", "D", "D", "C"]
    assert steps_of(work.replay(shelf, [move(0)]))[:2] == ["D", "C"]        # undone


def test_a_copy_made_ahead_is_used_once_and_is_the_file():
    work, shelf = desk.Desk(), Shelf()
    state = work.replay(shelf, [move(0)])
    desk.copy_ahead(state)
    assert ET.tostring(state["spare"].getroot()) == ET.tostring(state["tree"].getroot())
    after = work.replay(shelf, [move(0), move(1)])
    assert "spare" not in state and steps_of(state)[1] == "C" and steps_of(after)[1] == "D"


def test_an_edit_that_cannot_be_made_says_which():
    with pytest.raises(desk.Stopped) as stopped:
        desk.Desk().replay(Shelf(), [move(0), {"op": "move", "part": "P1", "measure": 99, "notes": [0], "steps": 1}])
    assert stopped.value.op == 1


def test_a_saved_version_goes_on_from_its_edits():
    work, shelf = desk.Desk(), Shelf()
    state = work.replay(shelf, [move(2)])
    fresh = work.renamed(state, "v2")
    assert work.kept("v2", []) is fresh and steps_of(fresh)[2] == "D"
    assert all(m.get(edits.EDITED) is None for m in fresh["tree"].getroot().iter("measure"))


def test_a_bar_as_it_was_is_not_gone_through_again_and_a_changed_one_is():
    tree, kept = edits.begin(ET.ElementTree(ET.fromstring(MUSIC))), {}
    first = edits.model(tree, kept=kept)
    assert first == edits.model(tree)
    edits.apply(tree, move(3))
    again = edits.model(tree, kept=kept)
    assert again == edits.model(tree) and again[3] != first[3] and again[2] is first[2]


def test_what_the_device_runs_needs_nothing_but_python():
    """`tools/desk_bundle.py` finds the modules by importing them as the
    device does: one that needs a library there is none of on it fails here."""
    sys.path.insert(0, str(ROOT / "tools"))
    import desk_bundle
    names = {p.name for p in desk_bundle.modules()}
    assert {"desk.py", "edits.py", "viewer.py", "sounding.py"} <= names
    assert not names & {"app.py", "store.py", "pipeline.py", "engines.py"}


def test_the_signs_the_device_draws_itself_are_the_engravers():
    pytest.importorskip("verovio")
    packed = json.loads((ROOT / "app" / "src" / "desk" / "glyphs.json").read_text(encoding="utf-8"))
    # Signs over several bars are built from no glyph (`render._repeat_sign`); their counts are any digits.
    wanted = [*(f"E08{n}" for n in range(10)), *render._STROKES.values(), *render._SQUARE.values()]
    assert {code: tuple(packed[code]) for code in packed} == {code: render._glyph(code) for code in wanted}
    assert {code: width for code, (_, width) in render._ORDINARY.items()} == {
        code: render._glyph(code)[1] for code in render._ORDINARY}
