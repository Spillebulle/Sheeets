"""A gap the first engine left in a bar, filled from its own second reading
(`gap_fill`).  The trees are built the way Copisteria writes them: one voice,
a `<forward>` where it placed nothing."""

from xml.etree import ElementTree as ET

from sheeets import gap_fill
from sheeets.transcribe import Doubt

TYPES = {1: "16th", 2: "eighth", 4: "quarter", 6: "quarter", 8: "half", 16: "whole"}


def _note(spec, chord=False):
    kind = spec[0]
    if kind == "f":
        node = ET.Element("forward")
        ET.SubElement(node, "duration").text = str(spec[1])
        return node
    node = ET.Element("note")
    if chord:
        ET.SubElement(node, "chord")
    if kind == "r":
        ET.SubElement(node, "rest")
        duration = spec[1]
    else:
        pitch = ET.SubElement(node, "pitch")
        ET.SubElement(pitch, "step").text = spec[1]
        ET.SubElement(pitch, "octave").text = "4"
        duration = spec[2]
    ET.SubElement(node, "duration").text = str(duration)
    ET.SubElement(node, "voice").text = "1"
    ET.SubElement(node, "type").text = TYPES[duration]
    return node


def score(*bars, time=(4, 4), words=None):
    """One part; each bar a list of ("n", step, duration) / ("r", duration) /
    ("f", duration) / ("b", duration) for a backup, in divisions of 4 a quarter."""
    root = ET.Element("score-partwise")
    part = ET.SubElement(root, "part", id="P1")
    for k, bar in enumerate(bars):
        measure = ET.SubElement(part, "measure", number=str(k + 1))
        if k == 0:
            attributes = ET.SubElement(measure, "attributes")
            ET.SubElement(attributes, "divisions").text = "4"
            stated = ET.SubElement(attributes, "time")
            ET.SubElement(stated, "beats").text = str(time[0])
            ET.SubElement(stated, "beat-type").text = str(time[1])
            clef = ET.SubElement(attributes, "clef")
            ET.SubElement(clef, "sign").text = "G"
            ET.SubElement(clef, "line").text = "2"
        if words and k in words:
            direction = ET.SubElement(measure, "direction", id="text-1")
            ET.SubElement(ET.SubElement(direction, "direction-type"), "words").text = words[k]
        for spec in bar:
            if spec[0] == "b":
                backup = ET.SubElement(measure, "backup")
                ET.SubElement(backup, "duration").text = str(spec[1])
                continue
            if spec[0] == "c":                   # a chord note on the one before
                measure.append(_note(("n", spec[1], spec[2]), chord=True))
                continue
            measure.append(_note(spec))
    return ET.ElementTree(root)


def events(tree, index=0):
    out = []
    for child in tree.getroot().find("part").findall("measure")[index]:
        if child.tag == "forward":
            out.append(("f", int(child.findtext("duration"))))
        elif child.tag == "note":
            out.append(("r" if child.find("rest") is not None else child.findtext("pitch/step"),
                        int(child.findtext("duration"))))
    return out


def test_a_gap_the_second_reading_fills_with_a_rest_is_written_as_that_rest():
    """bk-004 bar 17 read as a scan: quarter rest, G, nothing, G; the second
    reading has a quarter rest on beat 3, as the page draws."""
    tree = score([("r", 4), ("n", "G", 4), ("f", 4), ("n", "G", 4)])
    again = score([("r", 4), ("n", "G", 4), ("r", 4), ("n", "G", 4)])
    done = gap_fill.fill(tree, again)
    assert len(done) == 1
    assert events(tree) == [("r", 4), ("G", 4), ("r", 4), ("G", 4)]


def test_a_gap_filled_with_notes_keeps_the_words_over_the_bar():
    tree = score([("n", "C", 4), ("f", 8), ("n", "C", 4)], words={0: "Saucer"})
    again = score([("n", "C", 4), ("n", "D", 4), ("n", "E", 4), ("n", "C", 4)])
    assert gap_fill.fill(tree, again)
    assert events(tree) == [("C", 4), ("D", 4), ("E", 4), ("C", 4)]
    measure = tree.getroot().find("part").find("measure")
    assert measure.findtext("direction/direction-type/words") == "Saucer"


def test_a_chord_in_the_gap_comes_over_whole():
    tree = score([("n", "C", 4), ("f", 4), ("n", "C", 8)])
    again = score([("n", "C", 4), ("n", "E", 4), ("c", "G", 4), ("n", "C", 8)])
    assert gap_fill.fill(tree, again)
    assert events(tree) == [("C", 4), ("E", 4), ("G", 4), ("C", 8)]


def test_a_second_reading_that_lacks_a_note_of_the_first_fills_nothing():
    tree = score([("n", "C", 4), ("f", 4), ("n", "C", 8)])
    again = score([("n", "C", 4), ("r", 4), ("n", "D", 8)])
    assert gap_fill.fill(tree, again) == []
    assert events(tree) == [("C", 4), ("f", 4), ("C", 8)]


def test_notes_that_do_not_cover_the_gap_exactly_fill_nothing():
    """A second reading whose note is shorter than the gap leaves part of it
    unread too, and one whose note starts before the gap is another bar."""
    tree = score([("n", "C", 4), ("f", 8), ("n", "C", 4)])
    short = score([("n", "C", 4), ("n", "D", 4), ("f", 4), ("n", "C", 4)])
    assert gap_fill.fill(tree, short) == []
    tree = score([("n", "C", 4), ("f", 4), ("n", "C", 8)])
    over = score([("n", "C", 2), ("n", "D", 6), ("n", "C", 8)])
    assert gap_fill.fill(tree, over) == []


def test_a_bar_of_two_voices_is_not_filled():
    tree = score([("n", "C", 4), ("f", 4), ("n", "C", 8), ("b", 16), ("r", 16)])
    again = score([("n", "C", 4), ("n", "D", 4), ("n", "C", 8), ("b", 16), ("r", 16)])
    assert gap_fill.fill(tree, again) == []


def test_a_bar_the_second_reading_has_under_another_time_is_not_filled():
    tree = score([("n", "C", 4), ("f", 4), ("n", "C", 4)], time=(3, 4))
    again = score([("n", "C", 4), ("n", "D", 4), ("n", "C", 4)], time=(4, 4))
    assert gap_fill.fill(tree, again) == []


def test_a_bar_with_no_gap_is_left_though_the_second_reading_differs():
    tree = score([("n", "C", 8), ("n", "C", 8)])
    again = score([("n", "C", 8), ("n", "D", 8)])
    assert gap_fill.fill(tree, again) == []


def test_the_filled_bar_resolves_its_open_doubt_and_a_rest_gets_one_of_its_own():
    tree = score([("n", "C", 4), ("f", 4), ("n", "C", 8)],
                 [("r", 4), ("n", "G", 4), ("f", 4), ("n", "G", 4)])
    again = score([("n", "C", 4), ("n", "D", 4), ("n", "C", 8)],
                  [("r", 4), ("n", "G", 4), ("r", 4), ("n", "G", 4)])
    doubts = [Doubt(gap_fill.KIND, "the two differ", part="P1", measure=0,
                    suggestions=["the second reading's bar"])]
    done = gap_fill.fill(tree, again)
    numbered = []
    gap_fill.resolve(doubts, tree, done, Doubt, lambda t, ds: numbered.extend(ds))
    assert doubts[0].resolved == gap_fill.RESOLVED and not doubts[0].suggestions
    assert "Listed before: the two differ" in doubts[0].detail
    assert len(doubts) == 2 and doubts[1].measure == 1 and doubts[1].resolved == gap_fill.RESOLVED
    assert numbered == [doubts[1]]
