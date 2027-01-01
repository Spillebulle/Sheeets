"""`sign_beside`: what a repeat sign repeats goes on under the notes printed over the sign."""

from types import SimpleNamespace
from xml.etree import ElementTree as ET

from sheeets import sign_beside, signs
from sheeets.transcribe import Doubt

PAGE = [SimpleNamespace(page=1, first_measure=0, measures=20)]


def part(bars: list[str], signed=(), times=()) -> ET.ElementTree:
    """Each bar its notes, "F4 C5" and so on, quarters in 2/4."""
    root = ET.Element("score-partwise")
    p = ET.SubElement(root, "part", id="P1")
    for k, notes in enumerate(bars):
        m = ET.SubElement(p, "measure", number=str(k + 1))
        for at, beats in times:
            if at == k:
                t = ET.SubElement(ET.SubElement(m, "attributes"), "time")
                ET.SubElement(t, "beats").text, ET.SubElement(t, "beat-type").text = str(beats), "4"
        for name in notes.split():
            n = ET.SubElement(m, "note")
            u = ET.SubElement(n, "unpitched")
            ET.SubElement(u, "display-step").text, ET.SubElement(u, "display-octave").text = name
            ET.SubElement(n, "duration").text, ET.SubElement(n, "voice").text = "1", "1"
    signs._sign_bars(p.findall("measure"), set(signed), [])
    return ET.ElementTree(root)


def held(tree):
    out = []
    for m in tree.iter("measure"):
        out.append(" ".join("|" if c.tag == "backup" else c.findtext("unpitched/display-step")
                            + c.findtext("unpitched/display-octave") for c in m if c.tag in ("note", "backup")))
    return out


def test_the_groove_goes_on_under_the_notes_over_the_sign_and_alone_in_the_signs_after():
    """A drum kit part lost its groove in 84 of 116 bars: the cymbal over the
    first sign was taken for the bar, and copied for every sign after it."""
    tree, doubts = part(["F4 C5", "G5 G5", "G5 G5", "G5 G5", "D5 D5"], signed=(2, 3)), []
    assert sign_beside.write_out(tree, PAGE, {("P1", 1)}, doubts) == 3
    assert held(tree) == ["F4 C5", "G5 G5 | F4 C5", "F4 C5", "F4 C5", "D5 D5"]
    bar = tree.getroot().find("part").findall("measure")[1]
    assert [n.findtext("voice") for n in bar.findall("note")] == ["1", "1", "2", "2"]
    assert bar.findtext("backup/duration") == "2"
    # The sign after the notes would play them again; the next one repeats the groove.
    assert signs._signed(tree.getroot().find("part").findall("measure"))[0] == {3}


def test_it_is_asked_once_for_the_part_in_place_of_a_question_at_each_bar():
    doubts = [Doubt(sign_beside.KIND, "a sign", part="P1", measure=1), Doubt("text", "a word")]
    tree = part(["F4 C5", "G5 G5", "G5 A5"])
    sign_beside.write_out(tree, PAGE, {("P1", 1), ("P1", 2)}, doubts)
    assert [(d.kind, d.measure, d.bars) for d in doubts] == [("text", None, None), (sign_beside.KIND, 1, [1, 2])]


def test_notes_on_the_staff_are_the_bars_own_and_nothing_is_written():
    """A beat and the slashes that repeat it are boxed as such a sign too."""
    tree, doubts = part(["F4 C5", "C5 C5"]), []
    assert sign_beside.write_out(tree, PAGE, {("P1", 1)}, doubts) == 0
    assert held(tree) == ["F4 C5", "C5 C5"] and not doubts


def test_a_time_signature_said_again_does_not_end_the_groove_and_a_new_one_does():
    again = part(["F4 C5", "G5 G5"], times=[(0, 2), (1, 2)])
    assert sign_beside.write_out(again, PAGE, {("P1", 1)}, []) == 1
    new = part(["F4 C5", "G5 G5 G5"], times=[(0, 2), (1, 3)])
    assert sign_beside.write_out(new, PAGE, {("P1", 1)}, []) == 0
