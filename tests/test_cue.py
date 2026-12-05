"""Cue notes written in the editor: another player's music, printed small for
the player to count by, and never played."""

from xml.etree import ElementTree as ET

from sheeets import blank, edits, sounding


def four_notes(cue_first: bool = False) -> ET.ElementTree:
    tree = edits.begin(blank.piece({"title": "An invented part", "bars": 2,
                                    "instruments": [{"name": "Xylophone", "clefs": ["treble"]}]}))
    for k in range(4):
        edits.apply(tree, {"op": "write", "part": "P1", "measure": 0, "staff": 1, "layer": 1, "onset": str(k),
                           "type": "quarter", "dots": 0, "step": "CDEF"[k], "octave": 5, "cue": cue_first and k == 0})
    return tree


def test_a_note_made_a_cue_is_small_and_in_musicxml_order():
    tree = four_notes()
    done = edits.apply(tree, {"op": "cue", "part": "P1", "measure": 0, "notes": [0, 1]})
    notes = tree.getroot().findall(".//note")
    assert [child.tag for child in notes[0]][:2] == ["cue", "pitch"]
    assert notes[0].find("type").get("size") == "cue" and notes[2].find("cue") is None
    assert done.select == [("P1", 0, 0), ("P1", 0, 1)] and "cue" in done.said


def test_a_cue_is_the_players_own_note_again_when_asked():
    tree = four_notes(cue_first=True)
    edits.apply(tree, {"op": "cue", "part": "P1", "measure": 0, "notes": [0], "on": False})
    note = tree.getroot().find(".//note")
    assert note.find("cue") is None and "size" not in note.find("type").attrib


def test_a_note_written_as_a_cue_is_one_and_the_editor_is_told_so():
    tree = four_notes(cue_first=True)
    events = edits.model(tree)[0]["events"]
    assert [e["cue"] for e in events] == [True, False, False, False]


def test_a_cue_holds_no_tie_of_its_own():
    tree = four_notes()
    note = tree.getroot().find(".//note")
    edits._place(note, ET.Element("tie")).set("type", "start")
    edits.set_cue(note, True)
    assert note.find("tie") is None and note.find("cue") is not None


def test_a_cue_with_no_name_over_it_is_not_played():
    """It was: a cue the page drew was written as `<cue/>` and every note of it
    sounded in the player's own instrument.  One under another player's name
    is heard as that instrument (`test_sounding`)."""
    played = sounding.sound(edits.finish(four_notes(cue_first=True)))
    assert len(played["notes"]) == 3 and played["notes"][0][0] > 0


def test_a_cue_stays_one_when_the_bar_is_written_in_again():
    tree = four_notes(cue_first=True)
    edits.apply(tree, {"op": "write", "part": "P1", "measure": 0, "staff": 1, "layer": 1, "onset": "2",
                       "type": "eighth", "dots": 0, "step": "G", "octave": 5})
    assert tree.getroot().find(".//note").find("cue") is not None
