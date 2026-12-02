"""A person's decision about a doubt, applied to the file.

Nothing here runs unless someone looking at the bar beside the scan asked for
it: two engines read the bar differently, and they chose the other one.
"""

from xml.etree import ElementTree as ET

import pytest

from sheeets import decisions, notes
from tests.test_notes import note
from tests.test_transcribe import BAR, page


def _steps(tree, measure):
    bar = tree.getroot().find("part").findall("measure")[measure]
    return [n.findtext("pitch/step") for n in bar.findall("note")]


def test_the_other_engines_bar_takes_the_place_of_this_one():
    mine = page([BAR, BAR, BAR])
    theirs = page([BAR, note("G") + note("A") + note("B") + note("C"), BAR])
    said = decisions.take_bar(mine, theirs, "P1", 1)
    assert _steps(mine, 1) == ["G", "A", "B", "C"]
    assert _steps(mine, 0) == _steps(mine, 2) == ["C", "D", "E", "F"]
    assert "bar 2" in said


def test_the_bar_keeps_its_own_number_and_line_break():
    mine = page([BAR, BAR])
    bar = mine.getroot().find("part").findall("measure")[1]
    bar.insert(0, ET.fromstring('<print new-system="yes"/>'))
    bar.set("number", "17")
    theirs = page([BAR, note("G") + note("A") + note("B") + note("C")])
    decisions.take_bar(mine, theirs, "P1", 1)
    bar = mine.getroot().find("part").findall("measure")[1]
    assert bar.get("number") == "17" and bar.find("print").get("new-system") == "yes"


def test_bars_counted_in_different_units_keep_their_lengths():
    """Copisteria and Audiveris state durations in different `divisions`; a bar
    moved without restating them would be four times too long or too short."""
    mine = page([BAR, BAR], divisions=4)
    theirs = page([BAR, "".join(note(s, duration=1) for s in "GABC")], divisions=1)
    decisions.take_bar(mine, theirs, "P1", 1)
    tally = notes.staves(mine)[0].bars
    assert [e.duration for e in tally[1].events] == [e.duration for e in tally[0].events]


def test_a_bar_read_under_another_time_signature_is_refused():
    """A bar belongs to its line's clef, key and metre; taking one read under
    different ones brings the wrong notes under the right names."""
    mine = page([BAR, BAR])
    theirs = page([BAR, note("G") + note("A") + note("B") + note("C")], time=(3, 4))
    theirs.getroot().find("part").findall("measure")[1].insert(0, ET.fromstring(
        "<attributes><time><beats>2</beats><beat-type>4</beat-type></time></attributes>"))
    with pytest.raises(decisions.Refused):
        decisions.take_bar(mine, theirs, "P1", 1)
    assert _steps(mine, 1) == ["C", "D", "E", "F"]


def test_a_bar_the_other_engine_does_not_have_is_refused():
    mine = page([BAR, note("G") + note("A") + note("B") + note("C"),
                 note("E") + note("E") + note("E") + note("E")])
    theirs = page([BAR])
    with pytest.raises(decisions.Refused):
        decisions.take_bar(mine, theirs, "P1", 2)


def test_a_bar_whose_reading_states_no_key_or_time_can_still_be_taken():
    """On a real part Audiveris crashed on page 1, so its reading of page 2
    has no key or time in force at all: unknown, not different, and every bar
    offered was refused (2026-11-11)."""
    mine = page([BAR, BAR])
    theirs = page([BAR, note("G") + note("A") + note("B") + note("C")], key=None, time=None)
    for node in theirs.getroot().iter("key"):
        node.clear()
    decisions.take_bar(mine, theirs, "P1", 1)
    assert _steps(mine, 1) == ["G", "A", "B", "C"]


def test_the_words_over_a_bar_stay_when_the_other_engines_notes_are_taken():
    """They were read off the page's own text, by neither engine."""
    mine = page([BAR, BAR])
    bar = mine.getroot().find("part").findall("measure")[1]
    bar.insert(0, ET.fromstring(
        '<direction placement="above" id="text-tempo-1"><direction-type><words>rit.</words>'
        '</direction-type></direction>'))
    theirs = page([BAR, note("G") + note("A") + note("B") + note("C")])
    decisions.take_bar(mine, theirs, "P1", 1)
    bar = mine.getroot().find("part").findall("measure")[1]
    assert _steps(mine, 1) == ["G", "A", "B", "C"]
    assert [d.get("id") for d in bar.findall("direction")] == ["text-tempo-1"]


def test_a_dashed_line_that_ends_in_the_bar_still_ends_after_the_notes_taken():
    mine = page([BAR, BAR])
    bars = mine.getroot().find("part").findall("measure")
    for bar, at, kind, words in ((bars[0], 0, "start", "<words>rit.</words>"), (bars[1], 99, "stop", "")):
        bar.insert(at, ET.fromstring(
            '<direction placement="above" id="text-tempo-1"><direction-type>' + (
                words + "</direction-type><direction-type>" if words else "")
            + f'<dashes type="{kind}" number="1"/></direction-type></direction>'))
    decisions.take_bar(mine, page([BAR, note("G") + note("A") + note("B") + note("C")]), "P1", 1)
    bar = mine.getroot().find("part").findall("measure")[1]
    assert [child.tag for child in bar if child.tag in ("note", "direction")] == ["note"] * 4 + ["direction"]
    assert bar.find("direction/direction-type/dashes").get("type") == "stop"
