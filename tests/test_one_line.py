"""A one-line staff, read as five and written back on one line.

The answer keys of all eight engraved one-line pieces write the staff as
`<staff-lines>1</staff-lines>` under a percussion clef, every note unpitched
on E4 -- the line's place in MusicXML, where lines count up from the bottom of
a five-line staff.  Copisteria, given the page with four lines drawn round
the one, writes them on the middle line under whatever clef it guessed (no
clef is printed): B4 under a treble clef on snare-03 and g-snare-02, D3 under
a bass clef on g-snare-06.
"""

from xml.etree import ElementTree as ET

from sheeets import one_line
from sheeets.transcribe import PageRead
from tests.test_notes import score


def pitched(step, octave, alter=None, accidental=None):
    return ("<note><pitch><step>%s</step>%s<octave>%d</octave></pitch>"
            "<duration>4</duration><voice>1</voice><type>quarter</type>%s</note>"
            % (step, f"<alter>{alter}</alter>" if alter is not None else "", octave,
               f"<accidental>{accidental}</accidental>" if accidental else ""))


def tree_of(*bars, clef=("G", 2)):
    attributes = (f"<key><fifths>0</fifths></key><time><beats>4</beats><beat-type>4</beat-type>"
                  f"</time><clef><sign>{clef[0]}</sign><line>{clef[1]}</line></clef>")
    return score(list(bars), attributes=attributes)


def places(tree):
    out = []
    for measure in tree.getroot().find("part").findall("measure"):
        bar = []
        for note in measure.findall("note"):
            if note.find("rest") is not None:
                bar.append("rest")
            elif note.find("unpitched") is not None:
                u = note.find("unpitched")
                bar.append("x:" + u.findtext("display-step") + u.findtext("display-octave"))
            else:
                p = note.find("pitch")
                bar.append(p.findtext("step") + p.findtext("octave"))
        out.append(bar)
    return out


def test_notes_on_the_middle_line_are_written_unpitched_on_the_one_line():
    tree = tree_of(pitched("B", 4) * 4)
    found = one_line.write(tree, [PageRead(1, 0, 1, 1)], {1: 1})
    assert places(tree) == [["x:E4"] * 4]
    first = tree.getroot().find("part/measure/attributes")
    assert first.findtext("staff-details/staff-lines") == "1"
    assert (first.findtext("clef/sign"), first.findtext("clef/line")) == ("percussion", "2")
    assert [d["kind"] for d in found] == [one_line.ONE_LINE]
    assert found[0]["page"] == 1 and found[0]["resolved"]


def test_a_bass_clef_reading_is_moved_by_its_own_middle_line():
    """g-snare-06: Copisteria called the clef a bass clef and wrote every note
    D3, the middle line under it."""
    tree = tree_of(pitched("D", 3) + pitched("E", 3) + pitched("C", 3) + pitched("D", 3),
                   clef=("F", 4))
    one_line.write(tree, [PageRead(1, 0, 1, 1)], {1: 1})
    assert places(tree) == [["x:E4", "x:F4", "x:D4", "x:E4"]]


def test_a_note_off_the_line_keeps_its_distance_from_it():
    tree = tree_of(pitched("C", 5) + pitched("A", 4) + pitched("B", 4, alter=-1,
                                                              accidental="flat")
                   + pitched("D", 5))
    one_line.write(tree, [PageRead(1, 0, 1, 1)], {1: 1})
    assert places(tree) == [["x:F4", "x:D4", "x:E4", "x:G4"]]
    assert not list(tree.iter("accidental")) and not list(tree.iter("alter"))


def test_a_clef_change_read_inside_a_one_line_staff_is_taken_out():
    """No clef is printed on a one-line staff; one read in the middle of it is
    a guess about the drawn lines (snare-03 came back with a G clef and an F
    clef), and the notes after it are moved by it before it goes."""
    tree = tree_of(pitched("B", 4) * 4, pitched("B", 4) * 4)
    second = tree.getroot().find("part").findall("measure")[1]
    attributes = ET.Element("attributes")
    second.insert(0, attributes)
    ET.SubElement(ET.SubElement(attributes, "clef"), "sign").text = "F"
    ET.SubElement(attributes.find("clef"), "line").text = "4"
    for note in second.findall("note"):
        note.find("pitch/step").text, note.find("pitch/octave").text = "D", "3"
    one_line.write(tree, [PageRead(1, 0, 2, 1)], {1: 1})
    assert places(tree) == [["x:E4"] * 4, ["x:E4"] * 4]
    assert len(list(tree.iter("clef"))) == 1


def test_only_the_bars_of_a_one_line_page_are_moved_and_five_lines_come_back_after():
    tree = tree_of(pitched("B", 4) * 4, pitched("B", 4) * 4)
    one_line.write(tree, [PageRead(1, 0, 1, 1), PageRead(2, 1, 1, 1)], {1: 1})
    assert places(tree) == [["x:E4"] * 4, ["B4"] * 4]
    second = tree.getroot().find("part").findall("measure")[1].find("attributes")
    assert second.findtext("staff-details/staff-lines") == "5"
    assert (second.findtext("clef/sign"), second.findtext("clef/line")) == ("G", "2")


def test_a_rest_s_place_moves_with_the_notes():
    rest = ("<note><rest><display-step>B</display-step><display-octave>4</display-octave></rest>"
            "<duration>4</duration><voice>1</voice><type>quarter</type></note>")
    tree = tree_of(pitched("B", 4) * 3 + rest)
    one_line.write(tree, [PageRead(1, 0, 1, 1)], {1: 1})
    shown = tree.getroot().find("part/measure").findall("note")[3].find("rest")
    assert (shown.findtext("display-step"), shown.findtext("display-octave")) == ("E", "4")


def test_nothing_is_written_where_no_page_was_prepared():
    tree = tree_of(pitched("B", 4) * 4)
    before = ET.tostring(tree.getroot())
    assert one_line.write(tree, [PageRead(1, 0, 1, 1)], {}) == []
    assert ET.tostring(tree.getroot()) == before


def test_the_staff_details_follow_the_clef_in_the_order_musicxml_wants():
    tree = tree_of(pitched("B", 4) * 4)
    attributes = tree.getroot().find("part/measure/attributes")
    ET.SubElement(attributes, "measure-style")
    one_line.write(tree, [PageRead(1, 0, 1, 1)], {1: 1})
    order = [child.tag for child in attributes]
    assert order.index("clef") < order.index("staff-details") < order.index("measure-style")
