"""What a press on the device does less of, and that it does the same
(2026-12-11): the file copied by the C accelerator, its bars counted once a
state, the ends of what reaches over a barline found in one walk, a bar
known by what it holds without writing it out, and a frame shared by the
bars that state nothing."""

from xml.etree import ElementTree as ET

from sheeets import blank, edits
from sheeets.server import desk


def piece() -> ET.ElementTree:
    tree = edits.begin(blank.piece({"title": "A made-up piece", "bars": 5, "instruments": [
        {"name": "Vibraphone", "clefs": ["treble"]}, {"name": "Piano", "clefs": ["treble", "bass"]}]}))
    for part, staves in (("P1", 1), ("P2", 2)):
        for m in range(5):
            for staff in range(1, staves + 1):
                for k in range(4):
                    edits.apply(tree, {"op": "write", "part": part, "measure": m, "staff": staff, "layer": 1,
                                       "onset": str(k), "type": "quarter", "dots": 0,
                                       "step": "CDEFGAB"[(m + k) % 7], "octave": 4 if staff == 1 else 3})
    edits.apply(tree, {"op": "pitch", "part": "P1", "measure": 2, "notes": [0], "step": "G", "octave": 4})
    edits.apply(tree, {"op": "tie", "part": "P1", "measure": 1, "notes": [3], "on": True})
    edits.apply(tree, {"op": "slur", "part": "P1", "measure": 2, "note": 2, "to_measure": 3, "to_note": 1})
    return tree


def test_a_copy_of_a_file_is_the_file_and_changing_it_leaves_the_file_as_it_was():
    tree = piece()
    was = ET.tostring(tree.getroot())
    made = desk.copied(tree)
    assert ET.tostring(made.getroot()) == was
    edits.apply(made, {"op": "write", "part": "P1", "measure": 0, "staff": 1, "layer": 1, "onset": "0",
                       "type": "half", "dots": 0, "step": "A", "octave": 5})
    assert ET.tostring(tree.getroot()) == was != ET.tostring(made.getroot())


def test_every_end_of_what_reaches_over_a_barline_is_found_in_one_walk_in_file_order():
    part = piece().getroot().find("part")
    one_kind_at_a_time = tuple(tuple((node.get("type"), node.get("number")) for node in part.iter(tag))
                               for tag in sorted(desk._REACHING))
    assert desk._reaching(part) == one_kind_at_a_time
    assert any(one_kind_at_a_time)


def test_a_bar_is_known_by_what_it_holds_and_told_apart_from_one_written_out_otherwise():
    tree = piece()
    a, b = tree.getroot().find("part").findall("measure")[:2]
    assert edits._as_is(a) == edits._as_is(desk.copied(tree).getroot().find("part").find("measure"))
    assert edits._as_is(a) != edits._as_is(b)
    for change in (lambda m: m.set("number", "9"), lambda m: setattr(m.find("note"), "tail", " "),
                   lambda m: setattr(m.find("note/type"), "text", "half")):
        other = ET.fromstring(ET.tostring(a))
        change(other)
        assert ET.tostring(other) != ET.tostring(a) and edits._as_is(other) != edits._as_is(a)


def test_a_bar_gone_through_before_is_not_gone_through_again():
    tree, kept = piece(), {}
    first = edits.model(tree, {"m-0-1"}, kept)
    again = edits.model(desk.copied(tree), {"m-0-1"}, kept)
    assert again[0] is first[0]


def test_bars_that_state_nothing_read_under_the_frame_of_the_bar_before_and_a_change_is_their_own():
    tree = piece()
    part = tree.getroot().find("part")
    measures = part.findall("measure")
    attributes = ET.Element("attributes")
    ET.SubElement(ET.SubElement(attributes, "key"), "fifths").text = "2"
    measures[3].insert(0, attributes)
    frames = edits.frames(part)
    assert [f.keys.get(1, 0) for f in frames] == [0, 0, 0, 2, 2]
    assert frames[1] == frames[0] and frames[4] == frames[3]
    assert frames[3].keys is not frames[2].keys


def test_the_bars_of_a_state_are_counted_once_as_its_file_has_them():
    tree = piece()
    state = {"tree": tree, "origin": tree}
    assert desk.counted(state) == edits.origins(tree) == list(range(5))
    assert desk.counted(state) is desk.counted(state)
    assert desk.counted(state, "origin") == edits.origins(tree)
