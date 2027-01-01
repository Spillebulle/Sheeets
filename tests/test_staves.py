"""Staves a part states, and the structure Verovio needs to draw a reading at
all: a part states in its first bar every staff it uses, the parts number
their bars alike, no backup goes before its bar, no grace note is a chord
with nothing.  Measured 2026-12-19 (`NOTES.md`, "A reading Verovio cannot
draw"): a ninety-page book of mallet parts read with two staves from its
page 37 on crashed Verovio's process, so it could not be drawn, played or
edited."""

from xml.etree import ElementTree as ET

from sheeets import notes, score_xml
from sheeets import transcribe as tr
from sheeets.server import render
from tests.test_notes import note, score
from tests.test_transcribe import BAR, page

LOW = note("C", 3, staff=2, voice=5) + note("D", 3, staff=2, voice=5) \
    + note("E", 3, staff=2, voice=5) + note("F", 3, staff=2, voice=5)
UPPER = "".join(note(s, staff=1) for s in "CDEF")


def two_staves(bars: int = 1):
    """A page of one part on two staves, a G clef over an F clef."""
    tree = page(*[[UPPER + "<backup><duration>16</duration></backup>" + LOW] * bars], staves=2)
    attributes = tree.getroot().find("part/measure/attributes")
    clef = ET.SubElement(attributes, "clef", number="2")
    ET.SubElement(clef, "sign").text = "F"
    ET.SubElement(clef, "line").text = "4"
    attributes.find("clef").set("number", "1")
    return tree


def staves_in(part: ET.Element) -> list[tuple[int, str]]:
    return [(k, s.text) for k, m in enumerate(part.findall("measure")) for s in m.iter("staves")]


def test_a_part_states_in_its_first_bar_the_staves_a_later_page_brings():
    """The book's pages of a marimba on two staves stated `<staves>2</staves>`
    where they began, bar 878 of 2,704, and Verovio warned "Staff 2 cannot be
    found" for every note on staff 2 and then crashed."""
    doubts = []
    tree, _ = tr.join_pages([(1, page([BAR, BAR])), (2, two_staves())], doubts)
    part = tree.getroot().find("part")
    assert staves_in(part) == [(0, "2")]
    head = part.find("measure/attributes")
    assert [(c.get("number"), c.findtext("sign")) for c in head.findall("clef")] == \
        [(None, "G"), ("2", "F")]
    # the clef the page states is no clef change once the first bar states it
    assert [c.findtext("sign") for c in part.findall("measure")[2].iter("clef")] == ["G"]
    assert [m.tag for m in head].index("staves") < [m.tag for m in head].index("clef")
    repaired = [d for d in doubts if d.kind == tr.REPAIRED]
    assert len(repaired) == 1 and "2 staves stated in the first bar" in repaired[0].detail
    assert repaired[0].resolved
    assert [d.kind for d in doubts if d.page == 2] == [tr.PARTS_CHANGED]
    assert len(notes.staves(tree)) == 2


def test_a_page_read_as_two_one_staff_parts_is_the_two_staves_the_part_has_elsewhere():
    """The book's last movement was read as two parts of one staff where the
    other pages of the marimba were one part of two, and the second part was
    paired with nothing and left out."""
    lower = [note("C", 3) + note("D", 3) + note("E", 3) + note("F", 3)]
    third = page([BAR], lower)
    doubts = []
    tree, spans = tr.join_pages([(1, page([BAR])), (2, two_staves()), (3, third)], doubts)
    parts = tree.getroot().findall("part")
    assert len(parts) == 1 and spans[2].parts == 1
    bar = parts[0].findall("measure")[2]
    assert [(n.findtext("pitch/step"), n.findtext("staff"), n.findtext("voice"))
            for n in bar.findall("note")][4:] == [("C", "2", "5"), ("D", "2", "5"),
                                                  ("E", "2", "5"), ("F", "2", "5")]
    assert bar.find("backup/duration").text == "16"
    said = [d for d in doubts if d.page == 3]
    assert [d.kind for d in said] == [tr.PARTS_CHANGED] and said[0].resolved
    staves = notes.staves(tree)
    assert [len(b.notes) for b in staves[1].bars] == [0, 4, 4]


def test_parts_of_one_staff_are_not_made_staves_without_a_page_of_the_part_on_two():
    doubts = []
    tree, _ = tr.join_pages([(1, page([BAR])), (2, page([BAR], [BAR], time=None))], doubts)
    assert staves_in(tree.getroot().find("part")) == []
    assert [d.kind for d in doubts] == [tr.PARTS_CHANGED]
    assert "is not in the reading" in doubts[0].detail and not doubts[0].resolved


def test_every_part_numbers_its_bars_as_the_first_part_does():
    """A two-part reading on the server numbered its first part's opening bar
    0, a pickup, and its second part's 1; Verovio stops on the column
    ("Mismatching measure number")."""
    tree = page([BAR, BAR], [BAR, BAR])
    tree.getroot().find("part/measure").set("implicit", "yes")
    joined, _ = tr.join_pages([(1, tree)], [])
    numbers = [[(m.get("number"), m.get("implicit")) for m in p.findall("measure")]
               for p in joined.getroot().findall("part")]
    assert numbers == [[("0", "yes"), ("1", None)]] * 2


def test_the_written_file_states_a_staff_a_later_step_named():
    """The last check before a reading is written: a staff no `<staves>`
    states is stated, with a clef, and said as a repair."""
    tree = score([BAR, note("C", 3, duration=16, staff=2)], attributes="<clef><sign>G</sign><line>2</line></clef>")
    doubts = []
    tr.staves_declared(tree, doubts)
    part = tree.getroot().find("part")
    assert staves_in(part) == [(0, "2")]
    assert [(c.get("number"), c.findtext("sign")) for c in part.find("measure/attributes").findall("clef")] \
        == [(None, "G"), ("2", "G")]
    assert [d.kind for d in doubts] == [tr.REPAIRED]
    assert "staff 2 was named and never stated" in doubts[0].detail


def test_a_part_that_states_its_staves_once_in_its_first_bar_is_left_alone():
    tree = two_staves(3)
    before = ET.tostring(tree.getroot())
    assert score_xml.declare_staves(tree) == [] and score_xml.same_numbers(tree) == []
    assert ET.tostring(tree.getroot()) == before


def test_a_backup_to_before_the_bar_is_cut_to_its_start():
    """A bar rest made a bar long by `sanitize` left the backup that followed
    it at the rest's old length, and the next voice began before the bar."""
    tree = score([note(bar_rest=True, duration=24) + "<backup><duration>24</duration></backup>"
                  + note("C", duration=16, voice=2)],
                 attributes="<time><beats>4</beats><beat-type>4</beat-type></time>")
    said = score_xml.sanitize(tree)
    bar = tree.getroot().find("part/measure")
    assert bar.find("note/duration").text == "16"
    assert bar.find("backup/duration").text == "16"
    assert any("a backup of 24" in line for line in said)


def test_a_grace_note_that_is_a_chord_with_nothing_is_a_note_of_its_own():
    """Copisteria writes a grace note marked as a chord as the first of its
    voice after a backup: 139 on the sets and the server, and Verovio leaves
    every one out of the drawing."""
    grace = "<note><grace/><chord/><pitch><step>B</step><octave>5</octave></pitch><voice>2</voice><type>quarter</type></note>"
    tree = score([BAR + "<backup><duration>16</duration></backup>" + grace])
    said = score_xml.sanitize(tree)
    assert tree.getroot().find("part/measure").findall("note")[-1].find("chord") is None
    assert any("grace note" in line for line in said)
    chord = score([note("C") + note("E", chord=True) + note("D") + note("E") + note("F")])
    assert not any("grace" in line for line in score_xml.sanitize(chord))


def _text(tree) -> str:
    return ET.tostring(tree.getroot(), encoding="unicode")


def test_the_drawn_copy_states_the_staves_and_verovio_draws_it():
    """The readings already kept are drawn too: the copy Verovio is handed
    states the staves in its first bar (`render.for_verovio`); the file is
    not changed.  Unrepaired, this file crashes Verovio's process."""
    tree, _ = tr.join_pages([(1, page([BAR] * 4)), (2, two_staves(4))], [])
    # undo the repair, as a reading kept from before it has it
    part = tree.getroot().find("part")
    first = part.find("measure/attributes")
    first.remove(first.find("staves"))
    first.remove(first.findall("clef")[1])
    later = part.findall("measure")[4].find("attributes")
    if later is None:
        later = ET.Element("attributes")
        part.findall("measure")[4].insert(1, later)
    ET.SubElement(later, "staves").text = "2"
    broken = _text(tree)
    assert render._staves_wanted(broken)
    drawn = render.for_verovio(broken)
    assert "<staves>2</staves>" in drawn and drawn.index("<staves>") < drawn.index("</measure>")
    assert len(render.draw_pages(broken)) >= 1


def test_the_drawn_copy_of_an_ordinary_file_is_not_parsed_for_its_staves():
    assert not render._staves_wanted(_text(two_staves(3)))
    assert not render._staves_wanted(_text(page([BAR, BAR])))
    assert render._staves_wanted(_text(score([BAR, note("C", 3, duration=16, staff=2)])))


def test_the_drawn_copy_takes_the_chord_off_a_lone_grace_note():
    """A reading kept from before the repair, and one never to be read
    again, draws its grace notes too; the file is not changed."""
    grace = ("<note><grace/><chord/><pitch><step>B</step><octave>5</octave></pitch>"
             "<voice>2</voice><type>quarter</type></note>")
    text = _text(score([BAR + "<backup><duration>16</duration></backup>" + grace]))
    assert render._lone_grace(text) and render._staves_wanted(text)
    drawn = render.for_verovio(text)
    assert "<chord" not in drawn and "<grace" in drawn
    chord = _text(score([note("C") + note("E", chord=True) + note("D") + note("E") + note("F")]))
    assert not render._lone_grace(chord)
