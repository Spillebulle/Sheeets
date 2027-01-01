"""The other readings of a file of several printed parts, kept part for part,
and a card's other print as a second reading of the same bars."""
import xml.etree.ElementTree as ET

from sheeets import beside, decisions
from sheeets.transcribe import Doubt, PageRead

HEAD = ("<attributes><divisions>{}</divisions><key><fifths>0</fifths></key><time><beats>4</beats>"
        "<beat-type>4</beat-type></time><clef><sign>G</sign><line>2</line></clef></attributes>")


def bar(text, divisions=1):
    """"C5 E5" are two notes of equal length filling the bar, "C5+E5" a chord,
    "-" a bar of rest, "C5~" a rolled note."""
    if text == "-":
        return f'<note><rest measure="yes"/><duration>{4 * divisions}</duration></note>'
    out, groups = "", text.split()
    for group in groups:
        for k, one in enumerate(group.split("+")):
            roll = "<notations><ornaments><tremolo>3</tremolo></ornaments></notations>" if "~" in one else ""
            out += f"<note>{'<chord/>' if k else ''}<pitch><step>{one[0]}</step><octave>{one[1]}</octave>" \
                f"</pitch><duration>{4 * divisions // len(groups)}</duration>{roll}</note>"
    return out


def tree(*parts, divisions=1):
    listing = "".join(f'<score-part id="P{k}"><part-name>{k}</part-name></score-part>'
                      for k in range(1, len(parts) + 1))
    body = "".join(f'<part id="P{k}">' + "".join(
        f'<measure number="{n}">{HEAD.format(divisions) if n == 1 else ""}{bar(one, divisions)}</measure>'
        for n, one in enumerate(bars, start=1)) + "</part>" for k, bars in enumerate(parts, start=1))
    return ET.ElementTree(ET.fromstring(
        f'<score-partwise version="4.0"><part-list>{listing}</part-list>{body}</score-partwise>'))


TUNE = ["C5 D5", "E5 F5", "G5 A5", "B5 C5", "D5 E5"]


def test_every_parts_second_reading_lines_up_in_the_joined_file():
    """What was kept of a file of several parts was the last part's alone, and
    no bar of it could be taken (2027-01-01)."""
    one, two = TUNE, ["A4 B4", "-", "C5 C5"]
    file = tree(one, two + ["-", "-"])
    first = beside.laid(tree(one), tree(["C5 D5", "E5 G5", *TUNE[2:]], divisions=2))
    second = beside.laid(tree(two), tree(["A4 B4", "-", "C5 D5"]))
    other = beside.joined([first, second], file)
    for part, measure, want in (("P1", 1, ["E5", "G5"]), ("P2", 2, ["C5", "D5"])):
        taken = ET.ElementTree(ET.fromstring(ET.tostring(file.getroot())))
        decisions.take_bar(taken, other, part, measure)
        place = [p for p in taken.getroot().findall("part") if p.get("id") == part][0]
        notes = place.findall("measure")[measure].findall("note/pitch")
        assert [n.findtext("step") + n.findtext("octave") for n in notes] == want


def test_a_part_with_no_other_reading_offers_none_and_costs_the_others_nothing():
    file = tree(TUNE, TUNE)
    other = beside.joined([beside.laid(tree(TUNE), tree(["C5 C5", *TUNE[1:]])),
                           beside.nothing(tree(TUNE))], file)
    assert decisions.other_bar(file, other, "P1", 0) is not None
    assert decisions.other_bar(file, other, "P2", 0) is None


def test_a_bar_the_other_reading_lacks_moves_none_of_those_after_it():
    (part,) = beside.laid(tree(TUNE), tree([TUNE[0], *TUNE[2:]]))
    steps = [[n.text for n in m.iter("step")] for m in part.findall("measure")]
    assert steps == [["C", "D"], [], ["G", "A"], ["B", "C"], ["D", "E"]]


def test_a_signature_in_a_bar_the_file_lacks_is_in_force_after_it():
    other = tree([TUNE[0], "A3 A3 A3 A3", *TUNE[1:]])
    other.getroot().find("part")[1].insert(0, ET.fromstring(
        "<attributes><key><fifths>2</fifths></key></attributes>"))
    (part,) = beside.laid(tree(TUNE), other)
    assert part.findall("measure")[1].findtext("attributes/key/fifths") == "2"


SPANS = [PageRead(page=1, first_measure=0, measures=5, parts=1)]


def test_a_bar_the_two_prints_were_read_otherwise_in_is_a_doubt_and_can_be_taken():
    file, twin = tree(TUNE), tree(["C5 D5", "E5 G5", *TUNE[2:]], divisions=3)
    own = beside.laid(file, file)
    (doubt,), again = beside.copy_doubts(file, twin, SPANS, [], own)
    assert (doubt.kind, doubt.part, doubt.measure, doubt.page) == ("second-reading-differs", "P1", 1, 1)
    assert "this file has F5@2+2 where its second reading has G5@2+2" in doubt.detail
    other = beside.joined([again], file)
    decisions.take_bar(file, other, "P1", 1)
    assert [n.text for n in file.getroot().find("part")[1].iter("step")] == ["E", "G"]


def test_two_prints_read_the_same_say_nothing():
    assert beside.copy_doubts(tree(TUNE), tree(TUNE, divisions=2), SPANS, [], None) == ([], None)


def test_a_chord_in_another_order_is_the_same_chord():
    found, _ = beside.copy_doubts(tree(["C5+E5 D5"]), tree(["E5+C5 D5"]), SPANS, [], None)
    assert found == []


def test_a_roll_only_one_print_was_read_with_is_said():
    (doubt,), _ = beside.copy_doubts(tree(["C5~ D5"]), tree(["C5 D5"]), SPANS, [], None)
    assert "1 of them rolled in this file and 0 in the second reading" in doubt.detail


def test_a_bar_already_in_doubt_is_not_said_twice():
    known = [Doubt("bar-length", "too long", part="P1", measure=1)]
    assert beside.copy_doubts(tree(TUNE), tree(["C5 D5", "E5 G5", *TUNE[2:]]), SPANS, known, None)[0] == []
