"""The bars of a one-line stretch written on one line, and no others.

A real part changes between five lines and one inside a page and inside a
system (NOTES.md, "One-line staves on a real part"), so which bars are on one
line is asked bar by bar: where the first engine's own boxes for the bar's
notes and rests lie, against the stretches `detect.single.stretches` found.
"""

from types import SimpleNamespace
from xml.etree import ElementTree as ET

from sheeets import one_line
from sheeets.transcribe import PageRead
from tests.test_notes import score
from tests.test_one_line import pitched, places

PERCUSSION = ("<key><fifths>0</fifths></key><time><beats>4</beats><beat-type>4</beat-type>"
              "</time><clef><sign>percussion</sign></clef>")


def stretch(x0, x1, y=500.0, space=20.0):
    return SimpleNamespace(x0=x0, x1=x1, space=space, y_at=lambda x: y)


def token(x, y=500.0, cls="note_quarter"):
    return {"cls": {"v": cls}, "box": [x - 10, y - 8, x + 10, y + 8]}


def bars_at(*places_):
    """`bars_of` for a one-staff page: bar k's tokens are at `places_[k]`."""
    return lambda span: {(0, span.first_measure + k): list(tokens)
                         for k, tokens in enumerate(places_)}


def lines_of(tree):
    out = []
    for measure in tree.getroot().find("part").findall("measure"):
        out.append(measure.findtext("attributes/staff-details/staff-lines"))
    return out


def test_a_bar_is_on_a_stretch_when_its_notes_are_between_the_stretch_s_ends():
    tree = score([pitched("B", 4) * 4] * 4, attributes=PERCUSSION)
    bars = bars_at([token(300)], [token(700)], [token(1100)], [token(1500)])
    found, lost = one_line.stretch_bars(tree, [PageRead(1, 0, 4, 1)], bars,
                                        {1: [stretch(600, 1200)]})
    assert found == {1: {0: {1, 2}}} and lost == []


def test_a_stretch_on_another_line_of_the_page_is_not_this_bar_s():
    tree = score([pitched("B", 4) * 4] * 2, attributes=PERCUSSION)
    bars = bars_at([token(700, y=500)], [token(700, y=900)])
    found, _lost = one_line.stretch_bars(tree, [PageRead(1, 0, 2, 1)], bars,
                                         {1: [stretch(600, 1200, y=900)]})
    assert found == {1: {0: {1}}}


def test_only_the_bars_of_the_stretch_are_written_on_one_line_and_five_come_back_after():
    """The staff changes where the page's does: one line at the stretch's
    first bar, five again at the bar after its last, the clef that was in
    force stated again."""
    tree = score([pitched("B", 4) * 4] * 4, attributes=PERCUSSION)
    doubts = one_line.write(tree, [PageRead(1, 0, 4, 1)], {}, {1: {0: {1, 2}}})
    assert places(tree) == [["B4"] * 4, ["x:E4"] * 4, ["x:E4"] * 4, ["B4"] * 4]
    assert lines_of(tree) == [None, "1", None, "5"]
    measures = tree.getroot().find("part").findall("measure")
    assert measures[1].findtext("attributes/clef/sign") == "percussion"
    assert measures[3].findtext("attributes/clef/sign") == "percussion"
    assert [d["kind"] for d in doubts] == [one_line.ONE_LINE]
    assert doubts[0]["page"] == 1 and doubts[0]["measure"] == 1 and doubts[0]["resolved"]
    assert "2-3" in doubts[0]["detail"]


def test_a_rest_of_several_bars_on_a_stretch_is_all_its_measures():
    """MusicXML writes a rest of N bars as N measures and the page prints
    one: the measures after the first have no box of their own."""
    rest = '<note><rest measure="yes"/><duration>16</duration></note>'
    tree = score([pitched("B", 4) * 4, rest, rest, rest, pitched("B", 4) * 4],
                 attributes=PERCUSSION)
    first = tree.getroot().find("part").findall("measure")[1]
    style = ET.SubElement(ET.SubElement(first, "attributes"), "measure-style")
    ET.SubElement(style, "multiple-rest").text = "3"
    bars = lambda span: {(0, 0): [token(300)], (0, 1): [token(700, cls="multiRest")],
                         (0, 4): [token(1500)]}
    found, _lost = one_line.stretch_bars(tree, [PageRead(1, 0, 5, 1)], bars,
                                         {1: [stretch(600, 1200)]})
    assert found == {1: {0: {1, 2, 3}}}


def test_a_bar_with_no_box_is_as_the_bar_before_it_on_its_line():
    tree = score([pitched("B", 4) * 4] * 4, attributes=PERCUSSION)
    measures = tree.getroot().find("part").findall("measure")
    ET.SubElement(measures[2], "print").set("new-system", "yes")
    bars = bars_at([token(700)], [], [], [token(300, y=900)])
    found, _lost = one_line.stretch_bars(tree, [PageRead(1, 0, 4, 1)], bars,
                                         {1: [stretch(600, 1200)]})
    # bar 1 follows bar 0 on its line; bar 2 opens the next line and follows bar 3
    assert found == {1: {0: {0, 1}}}


def test_a_page_that_does_not_line_up_is_said_and_stays_on_five_lines():
    tree = score([pitched("B", 4) * 4] * 2, attributes=PERCUSSION)
    before = ET.tostring(tree.getroot())
    found, lost = one_line.stretch_bars(tree, [PageRead(1, 0, 2, 1)], lambda span: None,
                                        {1: [stretch(600, 1200)]})
    assert found == {} and lost == [1]
    assert one_line.write(tree, [PageRead(1, 0, 2, 1)], {}, found) == []
    assert ET.tostring(tree.getroot()) == before
    said = one_line.unplaced(lost, {1: [stretch(600, 1200)]})
    assert [(d["kind"], d["page"], d.get("resolved")) for d in said] == [
        (one_line.ONE_LINE, 1, None)]


def test_a_page_with_no_stretch_is_not_asked_about():
    tree = score([pitched("B", 4) * 4], attributes=PERCUSSION)

    def never(span):
        raise AssertionError("asked")

    assert one_line.stretch_bars(tree, [PageRead(1, 0, 1, 1)], never, {}) == ({}, [])


# ------------------------------------------------- no key under a percussion clef

def unpitched(step="G", octave=5):
    return ("<note><unpitched><display-step>%s</display-step><display-octave>%d"
            "</display-octave></unpitched><duration>4</duration><voice>1</voice>"
            "<type>quarter</type></note>" % (step, octave))


def clef_bar(tree, index, sign, line=None, key=None):
    measure = tree.getroot().find("part").findall("measure")[index]
    attributes = measure.find("attributes")
    if attributes is None:
        attributes = ET.Element("attributes")
        measure.insert(0, attributes)
    if key is not None:
        ET.SubElement(ET.SubElement(attributes, "key"), "fifths").text = str(key)
    clef = ET.SubElement(attributes, "clef")
    ET.SubElement(clef, "sign").text = sign
    if line:
        ET.SubElement(clef, "line").text = str(line)


def keys_of(tree):
    return [measure.findtext("attributes/key/fifths")
            for measure in tree.getroot().find("part").findall("measure")]


TWO_FLATS = ("<key><fifths>-2</fifths></key><time><beats>4</beats><beat-type>4</beat-type>"
             "</time><clef><sign>G</sign><line>2</line></clef>")


def test_a_key_carried_onto_a_percussion_clef_is_ended_there():
    """Seven of the first proofread part's remarks: two flats shown on its
    untuned lines.  They were the glockenspiel's from the line before; the
    file read the percussion clef and nothing ended the key."""
    tree = score([pitched("B", 4, alter=-1) * 4, unpitched() * 4, unpitched() * 4],
                 attributes=TWO_FLATS)
    clef_bar(tree, 1, "percussion")
    found = one_line.no_key_when_unpitched(tree)
    assert keys_of(tree) == ["-2", "0", None]
    assert [(d["kind"], d["measure"], d["resolved"]) for d in found] == [
        ("written-as-printed", 1, one_line.NO_KEY)]
    assert "2 flats" in found[0]["detail"]
    order = [child.tag for child in tree.getroot().find("part").findall("measure")[1].find("attributes")]
    assert order.index("key") < order.index("clef")


def test_the_key_is_stated_again_where_the_pitched_clef_comes_back_without_one():
    tree = score([pitched("B", 4, alter=-1) * 4, unpitched() * 4, pitched("B", 4, alter=-1) * 4],
                 attributes=TWO_FLATS)
    clef_bar(tree, 1, "percussion")
    clef_bar(tree, 2, "G", 2)
    found = one_line.no_key_when_unpitched(tree)
    assert keys_of(tree) == ["-2", "0", "-2"]
    assert [d["resolved"] for d in found] == [one_line.NO_KEY, "key restated"]


def test_a_key_the_file_states_at_the_returning_clef_is_the_one_kept():
    tree = score([pitched("B", 4, alter=-1) * 4, unpitched() * 4, pitched("F", 4, alter=1) * 4],
                 attributes=TWO_FLATS)
    clef_bar(tree, 1, "percussion")
    clef_bar(tree, 2, "G", 2, key=1)
    one_line.no_key_when_unpitched(tree)
    assert keys_of(tree) == ["-2", "0", "1"]


def test_a_key_is_left_where_a_note_under_the_percussion_clef_is_pitched():
    """Then the clef may be the misreading, and taking the signature off
    would respell a note: nothing is touched."""
    tree = score([pitched("B", 4, alter=-1) * 4, unpitched() * 3 + pitched("B", 4, alter=-1)],
                 attributes=TWO_FLATS)
    clef_bar(tree, 1, "percussion")
    before = ET.tostring(tree.getroot())
    assert one_line.no_key_when_unpitched(tree) == []
    assert ET.tostring(tree.getroot()) == before


def test_a_part_with_no_key_or_one_stated_at_the_clef_is_not_touched():
    plain = score([unpitched() * 4, unpitched() * 4], attributes=PERCUSSION)
    stated = score([pitched("B", 4, alter=-1) * 4, unpitched() * 4], attributes=TWO_FLATS)
    clef_bar(stated, 1, "percussion", key=0)
    for tree in (plain, stated):
        before = ET.tostring(tree.getroot())
        assert one_line.no_key_when_unpitched(tree) == []
        assert ET.tostring(tree.getroot()) == before
