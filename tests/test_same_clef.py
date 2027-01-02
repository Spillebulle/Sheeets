"""The second reading put under the file's clef where the staff has no pitch."""

import xml.etree.ElementTree as ET

from sheeets import grouped, same_clef, two_engines
from sheeets import notes as notes_mod


def _note(pitch, unpitched=False, beats=1):
    a, b, c = ("unpitched", "display-step", "display-octave") if unpitched else ("pitch", "step", "octave")
    return (f"<note><{a}><{b}>{pitch[0]}</{b}><{c}>{pitch[1]}</{c}></{a}><duration>{beats}</duration>"
            "<type>quarter</type></note>")


def _tree(bars, clefs, unpitched=False):
    """One staff; `bars` a list of lists of pitches, `clefs` bar -> sign."""
    made = []
    for k, bar in enumerate(bars):
        head = "<divisions>1</divisions>" if k == 0 else ""
        clef = f"<clef><sign>{clefs[k]}</sign></clef>" if k in clefs else ""
        made.append(f'<measure number="{k + 1}"><attributes>{head}{clef}</attributes>'
                    + "".join(_note(p, unpitched) for p in bar) + "</measure>")
    return ET.ElementTree(ET.fromstring(
        '<score-partwise><part-list><score-part id="P1"><part-name>x</part-name></score-part></part-list>'
        '<part id="P1">' + "".join(made) + "</part></score-partwise>"))


FILE = [["F4", "A4"], ["A4", "C5", "E5"], ["C5"], ["F4", "F4", "F4"], ["E5", "A4"], ["A4"]]
BASS = {"F4": "A2", "A4": "C3", "C5": "E3", "E5": "G3"}


def test_a_bass_clef_read_over_a_percussion_staff_changes_no_bar_but_is_said_once():
    """49 of a bass drum part's 55 bars differed, and every one only by that."""
    mine = _tree(FILE, {0: "percussion"}, unpitched=True)
    again = _tree([[BASS[p] for p in bar] for bar in FILE], {0: "F"})
    clefs = same_clef.put_under(mine, again)
    assert set(clefs.values()) == {12} and len(clefs) == 6
    assert [b.notes for b in notes_mod.staves(again)[0].bars] == [b.notes for b in notes_mod.staves(mine)[0].bars]
    assert [b.clef for b in notes_mod.staves(again)[0].bars] == ["percussion"] * 6
    doubts = two_engines.reread_doubts(mine, again, [("P1", 1, k) for k in range(6)], [], asked=False, clefs=clefs)
    (one,) = grouped.together(mine, doubts)
    assert one.bars == [0, 1, 2, 3, 4, 5] and "another clef" in one.detail and "12 lines and spaces lower" in one.detail


def test_a_real_difference_is_still_said_and_by_its_place_on_this_staff():
    mine = _tree(FILE, {0: "percussion"}, unpitched=True)
    twice = [[BASS[p] for p in bar] for bar in FILE]
    twice[2] = ["E3", "G3"]
    again = _tree(twice, {0: "F"})
    clefs = same_clef.put_under(mine, again)
    found = two_engines.reread_doubts(mine, again, [("P1", 1, k) for k in range(6)], [], asked=False, clefs=clefs)
    (other,) = [d for d in found if d.cause is None]
    assert other.measure == 2 and "x:E5@1+1" in other.detail and "G3" not in other.detail


def test_a_one_line_staff_has_no_clef_to_differ_in():
    """The sign at the head of each line was read as another clef at random."""
    mine = _tree(FILE, {0: "G", 2: "percussion", 4: "G"})
    again = _tree([[BASS[p] for p in bar] if k < 3 else bar for k, bar in enumerate(FILE)], {0: "F", 3: "G"})
    same_clef.put_under(mine, again, single=range(6))
    assert two_engines.reread_doubts(mine, again, [("P1", 1, k) for k in range(6) if k not in (2, 3)], [],
                                     asked=False) == []


def test_a_staff_of_pitches_keeps_what_was_read():
    mine = _tree(FILE, {0: "G"})
    again = _tree([[BASS[p] for p in bar] for bar in FILE], {0: "F"})
    before = ET.tostring(again.getroot())
    assert same_clef.put_under(mine, again) == {} and ET.tostring(again.getroot()) == before


def test_a_bar_written_since_as_the_second_reading_has_it_is_answered():
    mine = _tree([["F4"], ["A4", "C5", "F4", "G4"], ["A4", "C5", "F4", "G4"], ["E5"]], {0: "percussion"}, unpitched=True)
    again = _tree([["F4"], ["A4", "C5", "F4", "G4"], [], ["F4"]], {0: "percussion"}, unpitched=True)
    gone = ET.fromstring(ET.tostring(mine.getroot()))
    gone.findall("part/measure")[1].remove(gone.findall("part/measure")[1].findall("note")[3])
    gone.findall("part/measure")[2].remove(gone.findall("part/measure")[2].findall("note")[1])
    found = two_engines.reread_doubts(ET.ElementTree(gone), again, [("P1", 1, k) for k in range(4)], [], asked=False)
    assert [d.measure for d in found] == [1, 2, 3]
    signed = mine.getroot().findall("part/measure")
    for k, kind in ((2, "start"), (3, "stop")):
        style = ET.SubElement(signed[k].find("attributes"), "measure-style")
        ET.SubElement(style, "measure-repeat", {"type": kind}).text = "1"
    assert two_engines.reread_settled(mine, found) == 2
    assert [d.resolved for d in found] == [two_engines.SAME_NOW, two_engines.BY_ITS_SIGN, ""]


def _in_three(bars):
    """`_tree` under 3/4; a bar given as None holds a bar's rest."""
    tree = _tree([bar or [] for bar in bars], {0: "percussion"}, unpitched=True)
    measures = tree.getroot().findall("part/measure")
    measures[0].find("attributes").insert(1, ET.fromstring("<time><beats>3</beats><beat-type>4</beat-type></time>"))
    for bar, measure in zip(bars, measures):
        if bar is None:
            measure.append(ET.fromstring('<note><rest measure="yes"/><duration>3</duration></note>'))
    return tree


def test_a_second_reading_that_only_missed_notes_is_no_question_where_the_bar_fills_its_time():
    """65 such bars of 65 were right; where the second reading has more, one in four was wrong."""
    mine = _in_three([["F4", "A4", "F4"], ["F4", "A4"], ["F4", "A4", "F4"], ["F4", "A4", "F4"]])
    again = _in_three([["F4", "A4"], ["F4"], ["F4", "C5"], []])
    found = two_engines.reread_doubts(mine, again, [("P1", 1, k) for k in range(4)], [], asked=False)
    assert len(found) == 4
    assert two_engines.reread_settled(mine, found) == 2
    assert [d.resolved for d in found] == [two_engines.ONLY_LESS, "", "", two_engines.ONLY_LESS]


def test_a_bars_rest_read_as_a_whole_note_is_no_question_but_notes_over_a_rest_are():
    mine = _in_three([None, None])
    again = _in_three([["B4"], ["F4", "A4", "F4"]])
    whole = again.getroot().find("part/measure/note")
    whole.find("duration").text, whole.find("type").text = "3", "whole"
    found = two_engines.reread_doubts(mine, again, [("P1", 1, k) for k in range(2)], [], asked=False)
    assert two_engines.reread_settled(mine, found) == 1
    assert [d.resolved for d in found] == [two_engines.A_REST, ""]


def test_strokes_of_a_roll_taken_for_heads_are_the_second_readings_own_fault():
    """A rolled whole note on D3 and, as long and at its beat, "heads" on A2 and F2
    where the strokes stand under it: 49 such questions on 56 scans, none a head."""
    from types import SimpleNamespace as NS

    def note(pitch, onset=0, duration=4, roll=3):
        e = NS(onset=onset, duration=duration, pitch=pitch, roll=roll)
        e.key = lambda: (e.onset, e.duration, e.pitch)
        return e

    def strokes(notes, theirs):
        return two_engines._only_strokes(NS(notes=notes), theirs)

    d3 = (0, 4, "D3")
    assert strokes([note("D3")], [d3, (0, 4, "A2"), (0, 4, "F2")])
    assert not strokes([note("D3", roll=0)], [d3, (0, 4, "A2")])            # no roll there
    assert not strokes([note("D3")], [d3, (0, 2, "A2")])                    # another length
    assert not strokes([note("D3")], [(0, 4, "E3"), (0, 4, "A2")])          # its own note gone
    assert not strokes([note("D3")], [d3, (0, 4, "C3")])                    # right beside the head
    assert not strokes([note("D3", duration=1)], [(0, 1, "D3"), (0, 1, "A2")])


def test_one_note_the_second_reading_has_not_is_settled_only_where_its_head_is_seen():
    """4 of 27 such bars of real scans held a note nobody printed: a bar's rest or a count's
    digit as a whole note, a p as a half note (2027-01-02).  Where it missed several
    it had missed the bar, and all were right."""
    mine = _in_three([["F4", "A4", "F4"], ["F4", "A4", "F4"], ["F4", "A4", "F4"]])
    again = _in_three([["F4", "A4"], ["F4", "A4"], []])
    found = two_engines.reread_doubts(mine, again, [("P1", 1, k) for k in range(3)], [], asked=False)
    asked = []

    def printed(part, staff, measure, onset):
        asked.append((part, staff, measure, onset))
        return measure == 0

    assert two_engines.reread_settled(mine, found, printed) == 2
    assert [d.resolved for d in found] == [two_engines.ONLY_LESS, "", two_engines.ONLY_LESS]
    assert asked == [("P1", 1, 0, 2), ("P1", 1, 1, 2)]
