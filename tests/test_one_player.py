"""Two staves under one instrument's name are one part on two staves."""

from xml.etree import ElementTree as ET

from sheeets.transcribe import one_player


def page(clefs=("G", "F"), bars=(2, 2)):
    root = ET.Element("score-partwise")
    listed = ET.SubElement(root, "part-list")
    for n, (sign, count) in enumerate(zip(clefs, bars), start=1):
        ET.SubElement(listed, "score-part", id=f"P{n}")
        part = ET.SubElement(root, "part", id=f"P{n}")
        for k in range(count):
            measure = ET.SubElement(part, "measure", number=str(k + 1))
            if not k:
                stated = ET.SubElement(measure, "attributes")
                ET.SubElement(stated, "divisions").text = "1"
                clef = ET.SubElement(stated, "clef")
                ET.SubElement(clef, "sign").text = sign
                ET.SubElement(clef, "line").text = "2" if sign == "G" else "4"
            note = ET.SubElement(measure, "note")
            pitch = ET.SubElement(note, "pitch")
            ET.SubElement(pitch, "step").text = "C"
            ET.SubElement(pitch, "octave").text = "5" if n == 1 else "3"
            ET.SubElement(note, "duration").text = "4"
            ET.SubElement(note, "voice").text = "1"
            ET.SubElement(note, "type").text = "whole"
    return ET.ElementTree(root)


def test_a_marimba_on_two_staves_is_one_part():
    trees = {(0, "a"): page(), (1, "a"): page(bars=(3, 3))}
    assert one_player(trees, lambda: ["Mallets 1", "(Marimba)"], 4)
    for tree, bars in zip(trees.values(), (2, 3)):
        root = tree.getroot()
        part, = root.findall("part")
        assert [e.get("id") for e in root.findall("part-list/score-part")] == ["P1"]
        assert part.findtext("measure/attributes/staves") == "2"
        assert [(c.get("number") or "1", c.findtext("sign")) for c in part.iter("clef")] == [("1", "G"), ("2", "F")]
        assert len(part.findall("measure")) == bars
        last = part.findall("measure")[-1].findall("note")
        assert [(n.findtext("staff") or "1", n.findtext("pitch/octave"), n.findtext("duration")) for n in last] \
            == [("1", "5", "16"), ("2", "3", "16")]


def test_staves_named_for_two_players_or_not_at_all_stay_two_parts():
    for names in ([], ["Percussion 1"], ["Glockenspiel", "Timpani"], ["Marimba", "Vibraphone"], ["Timpani"]):
        trees = {(0, "a"): page()}
        assert not one_player(trees, lambda: names, 4)
        assert len(trees[(0, "a")].getroot().findall("part")) == 2


def test_two_trebles_or_staves_of_other_lengths_stay_two_parts():
    for given in (dict(clefs=("G", "G")), dict(bars=(2, 3))):
        assert not one_player({(0, "a"): page(**given)}, lambda: ["Marimba"], 4)


def test_one_page_of_another_shape_leaves_every_page_as_it_is():
    trees = {(0, "a"): page(), (1, "a"): page(clefs=("G",), bars=(2,))}
    assert not one_player(trees, lambda: ["Marimba"], 4)
    assert len(trees[(0, "a")].getroot().findall("part")) == 2
