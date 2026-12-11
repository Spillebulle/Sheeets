"""A person's edits applied to a file (`sheeets.edits`).

No engine and no server: every file is built here.  The claims that matter
most are the ones about what an edit does *not* do: it does not make a bar
add up, it does not touch a bar nobody named, and it says what it did.
"""

import copy
from fractions import Fraction as F
from xml.etree import ElementTree as ET

import pytest

from sheeets import edits, front_matter, notes, texts
from sheeets.edits import Refused


def note(pitch="C4", kind="quarter", ticks=4, *, chord=False, dots=0, voice="1", head=None,
         staff=None, extra=""):
    """One `<note>`: "C4", "F#4", "x:G5" for a percussion note, "rest" or "bar"."""
    if pitch == "bar":
        body = '<rest measure="yes"/>'
    elif pitch == "rest":
        body = "<rest/>"
    elif pitch.startswith("x:"):
        body = (f"<unpitched><display-step>{pitch[2]}</display-step>"
                f"<display-octave>{pitch[3]}</display-octave></unpitched>")
    else:
        alter = {"#": "<alter>1</alter>", "b": "<alter>-1</alter>"}.get(pitch[1], "")
        body = f"<pitch><step>{pitch[0]}</step>{alter}<octave>{pitch[-1]}</octave></pitch>"
    kind_xml = "" if pitch == "bar" else f"<type>{kind}</type>"
    return ("<note>" + ("<chord/>" if chord else "") + body + f"<duration>{ticks}</duration>"
            f"<voice>{voice}</voice>{kind_xml}" + "<dot/>" * dots
            + (f"<notehead>{head}</notehead>" if head else "")
            + (f"<staff>{staff}</staff>" if staff else "") + extra + "</note>")


def score(*bars, clef="G", time=(4, 4), divisions=4, key=0, parts=1):
    """A file of `parts` parts with these bars (each a string of notes)."""
    line = "" if clef == "percussion" else f"<line>{ {'G': 2, 'F': 4, 'C': 3}[clef] }</line>"
    head = (f"<attributes><divisions>{divisions}</divisions><key><fifths>{key}</fifths></key>"
            f"<time><beats>{time[0]}</beats><beat-type>{time[1]}</beat-type></time>"
            f"<clef><sign>{clef}</sign>{line}</clef></attributes>")
    out = "<score-partwise><part-list>" + "".join(
        f'<score-part id="P{p}"><part-name>Part {p}</part-name></score-part>'
        for p in range(1, parts + 1)) + "</part-list>"
    for p in range(1, parts + 1):
        out += f'<part id="P{p}">' + "".join(
            f'<measure number="{n}">{head if n == 1 else ""}{bar}</measure>'
            for n, bar in enumerate(bars, start=1)) + "</part>"
    return edits.begin(ET.ElementTree(ET.fromstring(out + "</score-partwise>")))


FOUR = note("C4") + note("D4") + note("E4") + note("F4")


def bar(tree, index=0, part=0):
    return tree.getroot().findall("part")[part].findall("measure")[index]


def spelled(tree, index=0, part=0):
    """A bar as (pitch, type) pairs in file order."""
    return [(edits._spelled(n), n.findtext("type")) for n in bar(tree, index, part).findall("note")]


def events(tree, index=0):
    """A bar the way the scoring reads it: (onset, length, pitch)."""
    return [e.key() for e in notes.staves(edits.finish(tree))[0].bars[index].events]


def do(tree, op, **fields):
    return edits.apply(tree, {"op": op, "part": "P1", "measure": 0, **fields})


def state(tree, index=0):
    part = tree.getroot().find("part")
    return edits.bar_state(part.findall("measure")[index], edits.frames(part)[index])


# ------------------------------------------------------------------ pitch


def test_a_note_moved_a_step_sits_on_the_next_line_or_space():
    tree = score(FOUR)
    done = do(tree, "move", notes=[0], steps=1)
    assert spelled(tree)[0] == ("D4", "quarter") and spelled(tree)[1:] == spelled(score(FOUR))[1:]
    assert "bar 1" in done.said and done.select == [("P1", 0, 0)]


def test_a_note_moved_past_b_goes_into_the_next_octave():
    tree = score(note("B4") + note("C4") + note("D4") + note("E4"))
    do(tree, "move", notes=[0], steps=1)
    assert spelled(tree)[0][0] == "C5"
    do(tree, "move", notes=[0], steps=-8)
    assert spelled(tree)[0][0] == "B3"


def test_a_percussion_note_is_moved_by_where_it_is_drawn():
    tree = score(note("x:G5", head="x") + note("x:C5") * 3, clef="percussion")
    do(tree, "move", notes=[0], steps=-2)
    assert spelled(tree)[0][0] == "x:E5"
    assert bar(tree).find("note").findtext("notehead") == "x"      # the head is kept


def test_moving_a_sharpened_note_leaves_the_sharp_behind():
    """The sharp belonged to the line the note was on.  A person who wants it
    on the new line says so; the editor does not guess it across."""
    tree = score(note("F#4", extra="<accidental>sharp</accidental>") + note("D4") * 3)
    do(tree, "move", notes=[0], steps=1)
    first = bar(tree).find("note")
    assert spelled(tree)[0][0] == "G4" and first.find("accidental") is None


def test_several_notes_are_moved_together_and_a_rest_among_them_is_left():
    tree = score(note("C4") + note("rest") + note("E4") + note("F4"))
    done = do(tree, "move", notes=[0, 1, 2], steps=2)
    assert [p for p, _ in spelled(tree)] == ["E4", "rest", "G4", "F4"]
    assert "2 notes" in done.said


def test_moving_only_a_rest_is_refused():
    tree = score(note("rest") + note("D4") * 3)
    with pytest.raises(Refused, match="rest"):
        do(tree, "move", notes=[0], steps=1)


def test_a_pitch_is_set_by_name():
    tree = score(FOUR)
    do(tree, "pitch", notes=[3], step="A", octave=5)
    assert spelled(tree)[3] == ("A5", "quarter")


def test_naming_a_pitch_on_a_rest_makes_it_a_note_of_the_same_length():
    tree = score(note("rest", "half", 8) + note("D4", "half", 8))
    do(tree, "pitch", notes=[0], step="G", octave=4)
    assert spelled(tree)[0] == ("G4", "half") and state(tree)["adds_up"]


def test_a_note_that_does_not_exist_is_refused_and_so_is_a_bar():
    tree = score(FOUR)
    with pytest.raises(Refused, match="no such note"):
        do(tree, "move", notes=[9], steps=1)
    with pytest.raises(Refused, match="no such bar"):
        edits.apply(tree, {"op": "move", "part": "P1", "measure": 5, "notes": [0], "steps": 1})
    with pytest.raises(Refused, match="no such part"):
        edits.apply(tree, {"op": "move", "part": "P9", "measure": 0, "notes": [0], "steps": 1})
    with pytest.raises(Refused, match="no such edit"):
        edits.apply(tree, {"op": "whistle"})


# --------------------------------------------------------------- duration


def test_a_shorter_length_leaves_the_bar_short_and_says_so_without_filling_it():
    """The whole point of the editor under "ingest as is": the bar is the
    person's, short or not.  Nothing pads it with a rest."""
    tree = score(FOUR)
    do(tree, "duration", notes=[0], type="eighth")
    assert [t for _, t in spelled(tree)] == ["eighth", "quarter", "quarter", "quarter"]
    assert len(bar(tree).findall("note")) == 4
    told = state(tree)
    assert not told["adds_up"] and told["length"] == F(7, 2) and told["expected"] == 4
    assert edits.flags(tree) == [{"part": "P1", "measure": 0, "number": "1", "expected": "4",
                                  "length": "7/2", "edited": True}]


def test_a_longer_length_leaves_the_bar_long_and_nothing_is_trimmed():
    tree = score(FOUR)
    do(tree, "duration", notes=[3], type="half")
    assert state(tree)["length"] == 5 and not state(tree)["adds_up"]
    assert len(bar(tree).findall("note")) == 4


def test_a_dot_adds_half_the_length_and_two_add_three_quarters():
    tree = score(FOUR)
    do(tree, "duration", notes=[0], dots=1)
    assert bar(tree).find("note").findtext("duration") == "6"
    do(tree, "duration", notes=[0], dots=2)
    assert bar(tree).find("note").findtext("duration") == "7"
    do(tree, "duration", notes=[0], dots=0)
    assert bar(tree).find("note").findtext("duration") == "4" and state(tree)["adds_up"]


def test_a_length_finer_than_the_file_counts_in_restates_every_length_exactly():
    """divisions 4 cannot write a 32nd (half a division).  The part is
    restated in finer divisions, every other note keeping its length."""
    tree = score(FOUR, FOUR)
    before = events(score(FOUR, FOUR), 1)
    do(tree, "duration", notes=[0], type="32nd")
    part = tree.getroot().find("part")
    assert part.findtext("measure/attributes/divisions") == "8"
    assert bar(tree).find("note").findtext("duration") == "1"
    assert events(tree, 1) == before


def test_a_chord_changes_length_as_one():
    tree = score(note("C4") + note("E4", chord=True) + note("D4") * 3)
    do(tree, "duration", notes=[1], type="half")
    assert [t for _, t in spelled(tree)][:2] == ["half", "half"]
    assert state(tree)["length"] == 5


def test_giving_a_whole_bar_rest_a_length_makes_it_an_ordinary_rest():
    tree = score(note("bar", ticks=16))
    assert state(tree)["adds_up"]
    do(tree, "duration", notes=[0], type="quarter")
    rest = bar(tree).find("note")
    assert rest.find("rest").get("measure") is None and rest.findtext("duration") == "4"
    assert not state(tree)["adds_up"]


def test_a_length_that_is_no_note_value_is_refused():
    tree = score(FOUR)
    with pytest.raises(Refused, match="no such note value"):
        do(tree, "duration", notes=[0], type="quaver")
    with pytest.raises(Refused, match="dots"):
        do(tree, "duration", notes=[0], dots=3)


def test_eighths_made_by_an_edit_are_beamed_by_the_beat_and_a_quarter_loses_its_beam():
    tree = score(FOUR)
    do(tree, "duration", notes=[0, 1], type="eighth")
    first, second, third = bar(tree).findall("note")[:3]
    assert [b.text for b in first.findall("beam")] == ["begin"]
    assert [b.text for b in second.findall("beam")] == ["end"]
    assert third.find("beam") is None
    do(tree, "duration", notes=[1], type="quarter")
    assert all(n.find("beam") is None for n in bar(tree).findall("note"))


def test_sixteenths_beside_an_eighth_get_their_second_beam_as_a_hook_or_a_pair():
    tree = score(note("C4", "eighth", 2) + note("D4", "eighth", 2) + note("E4", "half", 8)
                 + note("F4"))
    do(tree, "duration", notes=[1], type="16th")
    do(tree, "insert", after=1, step="D", octave=4, type="16th")
    a, b, c = bar(tree).findall("note")[:3]
    assert [x.text for x in a.findall("beam")] == ["begin"]
    assert [x.text for x in b.findall("beam")] == ["continue", "begin"]
    assert [x.text for x in c.findall("beam")] == ["end", "end"]
    assert state(tree)["adds_up"]


# ------------------------------------------------- beams and tuplet brackets
#
# The owner's bar 551 (2026-12-11), as the original prints it in 4/4: a
# sixteenth, a sixteenth rest and an eighth under one beam over the rest; a
# quarter; then an eighth and three sixteenth triplets, and two more, all
# under one beam to the end of the bar, the second beam broken between the
# triplets, and the 3s with no brackets.  Quarter = 12 ticks.


def trip(start=False, stop=False, pitch="x:B4", beams=""):
    marks = ('<tuplet type="start"/>' if start else "") + ('<tuplet type="stop"/>' if stop else "")
    return note(pitch, "16th", 2, extra="<time-modification><actual-notes>3</actual-notes>"
                "<normal-notes>2</normal-notes></time-modification>" + beams
                + (f"<notations>{marks}</notations>" if marks else ""))


def triplets(groups=3):
    return "".join(trip(True) + trip() + trip(stop=True) for _ in range(groups))


BAR_551 = (note("x:B4", "16th", 3) + note("rest", "16th", 3) + note("x:B4", "eighth", 6)
           + note("x:B4", "quarter", 12) + note("x:B4", "eighth", 6) + triplets(3))


def beams(tree, index=0):
    """Each note's beams, level by level ("" for none)."""
    return [" ".join(b.text for b in n.findall("beam")) for n in bar(tree, index).findall("note")]


def brackets(tree, index=0):
    return [t.get("bracket") for t in bar(tree, index).iter("tuplet") if t.get("type") == "start"]


def rebeamed(tree, index=0):
    part = tree.getroot().find("part")
    edits.rebeam(part.findall("measure")[index], edits.frames(part)[index])
    return tree


def test_a_rest_inside_a_beat_is_beamed_over_as_engravers_do():
    """The first beat of bar 551: the rest broke the beam in the app."""
    tree = rebeamed(score(BAR_551, clef="percussion", divisions=12))
    assert beams(tree)[:3] == ["begin forward hook", "", "end"]


def test_a_rest_at_either_end_of_a_beat_is_left_outside_the_beam():
    tree = rebeamed(score(note("rest", "16th", 1) + note("C4", "16th", 1) + note("D4", "16th", 1)
                          + note("rest", "16th", 1) + note("E4", "eighth", 2) + note("rest", "eighth", 2)
                          + note("F4", "half", 8)))
    assert beams(tree) == ["", "begin begin", "end end", "", "", "", ""]


def test_tuplets_one_after_another_share_one_beam_to_the_middle_or_end_of_the_bar():
    """Beats 3 and 4 of bar 551: one first beam over the eighth and the nine
    triplets, the second beam broken between the triplets."""
    tree = rebeamed(score(BAR_551, clef="percussion", divisions=12))
    assert beams(tree)[4:] == ["begin",
                               "continue begin", "continue continue", "continue end",
                               "continue begin", "continue continue", "continue end",
                               "continue begin", "continue continue", "end end"]


def test_tuplets_are_not_joined_across_the_middle_of_a_bar_of_four():
    tree = rebeamed(score(note("C4", "quarter", 12) + triplets(4) + note("D4", "quarter", 12),
                          divisions=12))
    first = beams(tree)[1:]
    assert [first[k].split()[0] for k in (0, 5, 6, 11)] == ["begin", "end", "begin", "end"]


def test_plain_notes_after_a_tuplet_are_not_joined_to_it_across_a_beat():
    """Bar 550 of the same part: the triplet beat and the next beat apart."""
    tree = rebeamed(score(note("C4", "quarter", 12) + note("C4", "quarter", 12) + note("C4", "eighth", 6)
                          + trip(True, pitch="C4") + trip(pitch="C4") + trip(stop=True, pitch="C4")
                          + note("C4", "eighth", 6) + note("C4", "eighth", 6), divisions=12))
    assert [b.split()[0] if b else "" for b in beams(tree)] == [
        "", "", "begin", "continue", "continue", "end", "begin", "end"]


def test_a_tuplet_under_one_beam_has_no_bracket_and_one_beamed_apart_has_one():
    """Verovio draws a bracket where the file says nothing unless the
    tuplet's notes are a beam of their own, so the stored bar had a bracket
    on two of its three triplets: what the editor writes says which."""
    tree = rebeamed(score(BAR_551, clef="percussion", divisions=12))
    assert brackets(tree) == ["no", "no", "no"]
    tree = rebeamed(score(note("C4", "half", 24) + trip(True, pitch="rest") + trip() + trip(stop=True)
                          + note("C4", "eighth", 6) + note("C4", "quarter", 12), divisions=12))
    assert brackets(tree) == ["yes"]


def test_a_bracket_a_person_chose_stays_while_the_tuplets_beams_stay():
    tree = rebeamed(score(BAR_551, clef="percussion", divisions=12))
    do(tree, "bracket", notes=[5], on=True)
    do(tree, "duration", notes=[3], type="quarter")         # draws the bar's beams again
    assert brackets(tree) == ["yes", "no", "no"]
    do(tree, "beam", notes=[8], on=False)                    # the second, out of the beam in part
    assert brackets(tree) == ["yes", "yes", "no"]


def test_a_tuplet_the_editor_writes_has_a_bracket_only_where_its_beam_does_not_hold_it():
    tree = score(note("C4", "eighth", 2) * 3 + note("D4", "eighth", 2) + note("E4", "half", 8))
    do(tree, "tuplet", notes=[0, 1, 2], actual=3)
    assert brackets(tree) == ["no"]
    assert beams(tree)[:3] == ["begin", "continue", "end"]


def test_joining_notes_makes_them_one_beam_and_cuts_them_out_of_the_beams_they_were_in():
    tree = score(note("C4", "eighth", 2) * 4 + note("D4", "half", 8))
    do(tree, "beam", notes=[1, 2], on=True)
    assert beams(tree) == ["", "begin", "end", "", ""]
    done = do(tree, "beam", notes=[0, 3], on=True)
    assert beams(tree) == ["begin", "continue", "continue", "end", ""]
    assert done.said == "4 notes joined by one beam in bar 1"


def test_taking_notes_out_of_a_beam_leaves_the_rest_of_it_joined():
    tree = rebeamed(score(note("C4", "16th", 1) * 4 + note("D4", "half", 8) + note("E4"), divisions=4))
    do(tree, "beam", notes=[1], on=False)
    assert beams(tree) == ["", "", "begin begin", "end end", "", ""]
    with pytest.raises(Refused, match="under a beam"):
        do(tree, "beam", notes=[0], on=False)


def test_a_beam_is_refused_over_a_quarter_over_two_voices_and_on_one_note():
    tree = score(note("C4", "eighth", 2) + note("D4") + note("E4", "eighth", 2) + note("F4", "half", 8))
    with pytest.raises(Refused, match="eighth notes and shorter"):
        do(tree, "beam", notes=[0, 2], on=True)
    with pytest.raises(Refused, match="two notes or more"):
        do(tree, "beam", notes=[0], on=True)
    two = score(note("C4", "eighth", 2) * 2 + note("C4", "half", 8) + note("C4") + "<backup><duration>16</duration></backup>"
                + note("G4", "eighth", 2, voice="2") * 2 + note("G4", "half", 8, voice="2") + note("G4", voice="2"))
    with pytest.raises(Refused, match="one voice"):
        do(two, "beam", notes=[0, 4], on=True)


def test_joining_a_tuplet_to_its_neighbours_takes_its_bracket_away_and_parting_them_gives_it_back():
    tree = score(note("C4", "eighth", 6) + note("C4", "eighth", 6) + triplets(1) + note("C4", "half", 24),
                 divisions=12)
    do(tree, "beam", notes=[1, 4], on=True)        # the eighth and the triplet
    assert brackets(tree) == ["no"]
    do(tree, "beam", notes=[3], on=False)          # its middle note
    assert brackets(tree) == ["yes"]


def test_a_beam_holds_a_tuplet_whole_or_lies_inside_it():
    """Verovio drew a beam that held part of a triplet and went on past it
    as one beam over everything, stems turned (2026-12-11)."""
    tree = score(note("C4", "eighth", 6) + note("C4", "eighth", 6) + triplets(2) + note("C4", "quarter", 12),
                 divisions=12)
    with pytest.raises(Refused, match="whole tuplet"):
        do(tree, "beam", notes=[1, 2], on=True)
    do(tree, "beam", notes=[1, 7], on=True)        # the eighth and both triplets
    do(tree, "beam", notes=[3], on=False)          # the first triplet's middle note
    assert beams(tree) == ["", "", "", "", "", "begin begin", "continue continue", "end end", ""]
    do(tree, "beam", notes=[3, 4], on=True)        # inside one tuplet is fine
    assert beams(tree)[3:5] == ["begin begin", "end end"]


def test_the_bracket_is_drawn_or_left_off_on_every_tuplet_a_selected_note_is_in():
    tree = score(BAR_551, clef="percussion", divisions=12)
    done = do(tree, "bracket", notes=[6, 9], on=True)
    assert brackets(tree) == ["yes", "yes", None] and done.said == "2 tuplets in bar 1 drawn with a bracket"
    do(tree, "bracket", notes=[5, 6, 7, 8, 9, 10, 11, 12, 13], on=False)
    assert brackets(tree) == ["no", "no", "no"]
    with pytest.raises(Refused, match="in a tuplet"):
        do(tree, "bracket", notes=[0], on=True)


def test_a_reading_keeps_its_beams_through_an_edit_that_changes_no_length():
    """Ingest as is: a pitch moved does not draw the bar's beams again."""
    read = (note("C4", "16th", 1, extra='<beam number="1">begin</beam><beam number="2">begin</beam>')
            + note("rest", "16th", 1)
            + note("D4", "16th", 1, extra='<beam number="1">end</beam><beam number="2">end</beam>')
            + note("E4", "16th", 1) + note("F4", "half", 8) + note("G4"))
    tree = score(read)
    do(tree, "move", notes=[0], steps=1)
    assert beams(tree) == ["begin begin", "", "end end", "", "", ""]


# ------------------------------------------------------- rests and notes


def test_a_note_made_a_rest_keeps_its_length_and_loses_what_only_a_note_has():
    tree = score(note("C4", head="x", extra="<stem>up</stem><beam number=\"1\">begin</beam>")
                 + note("D4") * 3)
    do(tree, "rest", notes=[0])
    first = bar(tree).find("note")
    assert spelled(tree)[0] == ("rest", "quarter") and first.findtext("duration") == "4"
    assert all(first.find(tag) is None for tag in ("notehead", "stem", "beam"))
    assert state(tree)["adds_up"]


def test_a_chord_made_a_rest_becomes_one_rest():
    tree = score(note("C4") + note("E4", chord=True) + note("G4", chord=True) + note("D4") * 3)
    done = do(tree, "rest", notes=[1])
    assert [p for p, _ in spelled(tree)] == ["rest", "D4", "D4", "D4"]
    assert done.select == [("P1", 0, 0)] and state(tree)["adds_up"]


def test_a_rest_made_a_note_is_unpitched_under_a_percussion_clef_and_pitched_otherwise():
    drums = score(note("rest") + note("x:C5") * 3, clef="percussion")
    do(drums, "note", notes=[0], step="C", octave=5)
    assert spelled(drums)[0] == ("x:C5", "quarter")
    tune = score(note("rest") + note("D4") * 3)
    do(tune, "note", notes=[0], step="C", octave=5)
    assert spelled(tune)[0] == ("C5", "quarter")


def test_a_new_note_takes_the_key_signature_and_shows_no_accidental():
    tree = score(note("rest") + note("D4") * 3, key=2)
    do(tree, "note", notes=[0], step="F", octave=4)
    first = bar(tree).find("note")
    assert spelled(tree)[0][0] == "F#4" and first.find("accidental") is None


def test_a_whole_bar_rest_made_a_note_is_a_note_of_the_whole_bar():
    tree = score(note("bar", ticks=16))
    do(tree, "note", notes=[0], step="C", octave=4)
    assert spelled(tree) == [("C4", "whole")] and state(tree)["adds_up"]
    odd = score(note("bar", ticks=20), time=(5, 4))
    with pytest.raises(Refused, match="length first"):
        do(odd, "note", notes=[0], step="C", octave=4)


def test_making_a_note_of_a_note_is_refused():
    with pytest.raises(Refused, match="note already"):
        do(score(FOUR), "note", notes=[0], step="C", octave=4)


# ------------------------------------------------------ heads, rolls, ties


def test_a_notehead_is_written_and_a_normal_one_is_written_as_nothing():
    tree = score(note("x:G5") * 4, clef="percussion")
    done = do(tree, "head", notes=[0, 1, 2, 3], head="x")
    assert [n.findtext("notehead") for n in bar(tree).findall("note")] == ["x"] * 4
    assert "4 noteheads" in done.said and events(tree) == events(score(note("x:G5") * 4,
                                                                         clef="percussion"))
    do(tree, "head", notes=[1], head="normal")
    assert bar(tree).findall("note")[1].find("notehead") is None
    do(tree, "head", notes=[2], head="diamond")
    assert notes.staves(edits.finish(tree))[0].bars[0].events[2].head == "diamond"


def test_a_notehead_goes_where_musicxml_wants_it_in_the_note():
    """After `<stem>` and before `<beam>`: MuseScore refuses a file whose
    note has its children out of order."""
    tree = score(note("x:G5", extra='<stem>up</stem><beam number="1">begin</beam>') * 4,
                 clef="percussion")
    do(tree, "head", notes=[0], head="triangle")
    tags = [c.tag for c in bar(tree).find("note")]
    assert tags.index("stem") < tags.index("notehead") < tags.index("beam")


def test_an_unknown_notehead_and_a_head_for_a_rest_are_refused():
    tree = score(note("rest") + note("C4") * 3)
    with pytest.raises(Refused, match="no such notehead"):
        do(tree, "head", notes=[1], head="heart")
    with pytest.raises(Refused, match="rest has no notehead"):
        do(tree, "head", notes=[0], head="x")


def test_a_roll_is_strokes_on_the_stem_as_the_scoring_reads_them():
    tree = score(note("x:C5", "whole", 16), clef="percussion")
    do(tree, "tremolo", notes=[0], strokes=3)
    assert notes.staves(edits.finish(tree))[0].bars[0].events[0].roll == 3
    edits.begin(tree)
    do(tree, "tremolo", notes=[0], strokes=2)
    assert [t.text for t in bar(tree).iter("tremolo")] == ["2"]
    do(tree, "tremolo", notes=[0], strokes=0)
    assert bar(tree).find("note").find("notations") is None
    with pytest.raises(Refused, match="strokes"):
        do(tree, "tremolo", notes=[0], strokes=7)


def test_a_tie_joins_a_note_to_the_same_note_after_it_even_over_the_barline():
    tree = score(note("C4") * 4, note("C4") * 4)
    do(tree, "tie", notes=[0])
    first, second = bar(tree).findall("note")[:2]
    assert [t.get("type") for t in first.findall("tie")] == ["start"]
    assert [t.get("type") for t in second.findall("tie")] == ["stop"]
    assert first.find("notations/tied").get("type") == "start"
    done = do(tree, "tie", notes=[3])
    assert bar(tree, 1).find("note").find("tie").get("type") == "stop"
    assert done.bars == [("P1", 0), ("P1", 1)]
    assert notes.staves(edits.finish(tree))[0].bars[0].events[3].tied


def test_a_tie_to_a_different_note_is_refused_not_written_as_a_slur():
    tree = score(FOUR)
    with pytest.raises(Refused, match="same note"):
        do(tree, "tie", notes=[0])
    with pytest.raises(Refused, match="same note"):
        do(tree, "tie", notes=[3])          # nothing follows it at all


def test_a_tie_taken_off_is_taken_off_both_notes():
    tree = score(note("C4") * 4)
    do(tree, "tie", notes=[0])
    do(tree, "tie", notes=[0], on=False)
    assert ET.tostring(bar(edits.finish(tree))) == ET.tostring(
        bar(edits.finish(score(note("C4") * 4))))


def test_an_accidental_changes_the_pitch_and_is_printed():
    tree = score(FOUR)
    do(tree, "accidental", notes=[3], alter=1)
    last = bar(tree).findall("note")[3]
    assert spelled(tree)[3][0] == "F#4" and last.findtext("accidental") == "sharp"
    do(tree, "accidental", notes=[3], alter=0)
    assert spelled(tree)[3][0] == "F4" and last.findtext("accidental") == "natural"
    assert last.find("pitch/alter") is None


def test_a_percussion_note_takes_no_accidental():
    tree = score(note("x:C5") * 4, clef="percussion")
    with pytest.raises(Refused, match="percussion"):
        do(tree, "accidental", notes=[0], alter=1)


# ---------------------------------------------------------------- tuplets


def test_three_eighths_made_a_triplet_take_the_time_of_two():
    tree = score(note("C4", "eighth", 2) * 3 + note("D4", "half", 8) + note("E4", "eighth", 2))
    assert state(tree)["length"] == 4
    done = do(tree, "tuplet", notes=[0, 1, 2], actual=3)
    made = bar(tree).findall("note")
    assert [n.findtext("time-modification/actual-notes") for n in made[:3]] == ["3"] * 3
    assert made[0].find("notations/tuplet").get("type") == "start"
    assert made[2].find("notations/tuplet").get("type") == "stop"
    assert made[1].find("notations") is None
    assert events(tree)[:3] == [(F(0), F(1, 3), "C4"), (F(1, 3), F(1, 3), "C4"),
                                (F(2, 3), F(1, 3), "C4")]
    assert "3 in the time of 2" in done.said
    assert state(tree)["length"] == F(7, 2)      # and the bar is as long as that makes it


def test_a_triplet_restates_divisions_that_cannot_hold_a_third():
    tree = score(note("C4") * 3 + note("D4", "half", 8), divisions=4)
    do(tree, "tuplet", notes=[0, 1, 2], actual=3)
    assert tree.getroot().findtext("part/measure/attributes/divisions") == "12"
    assert state(tree)["adds_up"]


def test_a_tuplet_written_plain_again_gets_its_lengths_back():
    tree = score(note("C4", "eighth", 2) * 3 + note("D4", "half", 8) + note("E4", "eighth", 2))
    before = events(score(
        note("C4", "eighth", 2) * 3 + note("D4", "half", 8) + note("E4", "eighth", 2)))
    do(tree, "tuplet", notes=[0, 1, 2], actual=3)
    do(tree, "tuplet", notes=[0, 1, 2], actual=0)
    assert all(n.find("time-modification") is None and n.find("notations") is None
               for n in bar(tree).findall("note"))
    assert state(tree)["length"] == 4 and events(tree) == before


def test_a_quintuplet_is_five_in_the_time_of_four_unless_told_otherwise():
    tree = score(note("C4", "16th", 1) * 5 + note("D4", "half", 8) + note("E4"))
    do(tree, "tuplet", notes=[0, 1, 2, 3, 4], actual=5)
    assert bar(tree).find("note").findtext("time-modification/normal-notes") == "4"
    assert state(tree)["adds_up"]
    do(tree, "tuplet", notes=[0, 1, 2, 3, 4], actual=5, normal=3)
    assert bar(tree).find("note").findtext("time-modification/normal-notes") == "3"
    assert not state(tree)["adds_up"]


# ------------------------------------------------------ writing and deleting


def test_a_note_written_after_another_makes_the_bar_longer_and_is_the_one_selected():
    tree = score(FOUR)
    done = do(tree, "insert", after=1, step="G", octave=4, type="eighth")
    assert [p for p, _ in spelled(tree)] == ["C4", "D4", "G4", "E4", "F4"]
    assert done.select == [("P1", 0, 2)]
    assert state(tree)["length"] == F(9, 2) and not state(tree)["adds_up"]


def test_a_note_written_at_the_start_of_a_bar_comes_first():
    tree = score(FOUR)
    do(tree, "insert", after=-1, step="B", octave=3, type="quarter")
    assert spelled(tree)[0] == ("B3", "quarter") and len(spelled(tree)) == 5
    assert bar(tree).find("attributes") is not None       # and the bar still says its clef


def test_the_first_note_written_into_an_empty_bar_takes_the_place_of_its_rest():
    tree = score(note("bar", ticks=16), clef="percussion")
    do(tree, "insert", after=0, step="C", octave=5, type="quarter")
    assert spelled(tree) == [("x:C5", "quarter")]
    do(tree, "insert", after=0, rest=True, type="half", dots=1)
    assert spelled(tree) == [("x:C5", "quarter"), ("rest", "half")] and state(tree)["adds_up"]


def test_a_note_added_to_a_chord_sounds_with_it_and_takes_its_length():
    tree = score(note("x:F4", "eighth", 2) + note("x:C5", "eighth", 2) + note("x:C5") * 3,
                 clef="percussion")
    done = do(tree, "insert", after=0, chord=True, step="G", octave=5)
    made = bar(tree).findall("note")
    assert made[1].find("chord") is not None and made[1].findtext("type") == "eighth"
    assert events(tree)[:2] == [(F(0), F(1, 2), "x:F4"), (F(0), F(1, 2), "x:G5")]
    assert done.select == [("P1", 0, 1)] and state(tree)["adds_up"]
    with pytest.raises(Refused, match="already"):
        do(tree, "insert", after=0, chord=True, step="G", octave=5)


def test_a_chord_cannot_be_built_on_a_rest():
    tree = score(note("rest") + note("C4") * 3)
    with pytest.raises(Refused, match="chord"):
        do(tree, "insert", after=0, chord=True, step="G", octave=5)


def test_a_note_written_into_a_second_voice_stays_in_that_voice():
    two = (note("C5", "half", 8) * 2 + "<backup><duration>16</duration></backup>"
           + note("C4", "whole", 16, voice="2"))
    tree = score(two)
    do(tree, "insert", after=2, step="D", octave=4, type="quarter")
    made = bar(tree).findall("note")
    assert made[3].findtext("voice") == "2" and spelled(tree)[3][0] == "D4"
    told = state(tree)
    assert not told["adds_up"] and {v["voice"]: v["length"] for v in told["voices"]} == {
        "1": "4", "2": "5"}


def test_a_deleted_note_is_gone_and_nothing_is_put_in_its_place():
    tree = score(FOUR)
    done = do(tree, "delete", notes=[1])
    assert [p for p, _ in spelled(tree)] == ["C4", "E4", "F4"]
    assert state(tree)["length"] == 3 and not state(tree)["adds_up"]
    assert done.select == [("P1", 0, 1)]


def test_deleting_the_first_note_of_a_chord_leaves_the_rest_of_it_a_chord():
    tree = score(note("C4") + note("E4", chord=True) + note("G4", chord=True) + note("D4") * 3)
    do(tree, "delete", notes=[0])
    made = bar(tree).findall("note")
    assert [p for p, _ in spelled(tree)] == ["E4", "G4", "D4", "D4", "D4"]
    assert made[0].find("chord") is None and made[1].find("chord") is not None
    assert state(tree)["adds_up"]


def test_deleting_one_note_of_a_chord_does_not_shorten_the_bar():
    tree = score(note("C4") + note("E4", chord=True) + note("D4") * 3)
    do(tree, "delete", notes=[1])
    assert [p for p, _ in spelled(tree)] == ["C4", "D4", "D4", "D4"] and state(tree)["adds_up"]


def test_every_note_of_a_bar_can_be_deleted_and_the_bar_is_then_empty_and_flagged():
    tree = score(FOUR)
    done = do(tree, "delete", notes=[0, 1, 2, 3])
    assert bar(tree).findall("note") == [] and done.select == []
    assert not state(tree)["adds_up"]


# -------------------------------------------------------------------- bars


def numbers(tree, part=0):
    return [m.get("number") for m in tree.getroot().findall("part")[part].findall("measure")]


def test_a_bar_put_in_is_empty_takes_the_next_number_and_moves_the_ones_after_it():
    tree = score(FOUR, FOUR, FOUR)
    done = edits.apply(tree, {"op": "insert-bar", "measure": 0, "where": "after"})
    assert numbers(tree) == ["1", "2", "3", "4"]
    assert bar(tree, 1).find("note/rest").get("measure") == "yes"
    assert bar(tree, 1).findtext("note/duration") == "16"
    assert edits.origins(tree) == [0, None, 1, 2] and "bar 2" in done.said
    assert state(tree, 1)["adds_up"]


def test_a_bar_put_in_first_takes_over_the_clef_key_and_time_the_first_bar_stated():
    tree = score(FOUR, FOUR)
    edits.apply(tree, {"op": "insert-bar", "measure": 0, "where": "before"})
    assert bar(tree, 0).find("attributes/clef") is not None
    assert bar(tree, 1).find("attributes") is None
    assert numbers(tree) == ["1", "2", "3"] and edits.origins(tree) == [None, 0, 1]
    assert events(tree, 1) == events(score(FOUR))


def test_a_bar_goes_into_every_part_at_the_same_place():
    tree = score(FOUR, FOUR, parts=2)
    done = edits.apply(tree, {"op": "insert-bar", "measure": 1, "where": "before"})
    assert numbers(tree, 0) == numbers(tree, 1) == ["1", "2", "3"]
    assert done.bars == [("P1", 1), ("P2", 1)]


def test_a_bar_in_three_four_is_put_in_three_quarters_long():
    tree = score(note("C4") * 3, time=(3, 4))
    edits.apply(tree, {"op": "insert-bar", "measure": 0})
    assert bar(tree, 1).findtext("note/duration") == "12"


def test_numbers_after_a_gap_are_not_moved_by_a_bar_put_in_before_it():
    """A gap in the numbering is the page saying bars are missing there; a
    bar put in before it uses the gap up and leaves the later numbers be."""
    tree = score(FOUR, FOUR, FOUR)
    bar(tree, 2).set("number", "10")
    edits.apply(tree, {"op": "insert-bar", "measure": 1})
    assert numbers(tree) == ["1", "2", "3", "10"]


def test_a_bar_taken_out_gives_its_line_break_and_its_signatures_to_the_next():
    tree = score(FOUR, FOUR, FOUR)
    bar(tree, 1).insert(0, ET.fromstring('<print new-system="yes"/>'))
    edits.apply(tree, {"op": "delete-bar", "measure": 1})
    assert numbers(tree) == ["1", "2"] and bar(tree, 1).find("print") is not None
    assert edits.origins(tree) == [0, 2]
    edits.apply(tree, {"op": "delete-bar", "measure": 0})
    assert bar(tree, 0).findtext("attributes/divisions") == "4"
    assert bar(tree, 0).find("attributes/clef") is not None and numbers(tree) == ["1"]
    with pytest.raises(Refused, match="only bar"):
        edits.apply(tree, {"op": "delete-bar", "measure": 0})


def test_a_bar_written_again_is_the_same_notes_without_the_first_bars_signatures():
    tree = score(FOUR, note("G4", "whole", 16))
    done = edits.apply(tree, {"op": "duplicate-bar", "measure": 0})
    assert numbers(tree) == ["1", "2", "3"] and spelled(tree, 1) == spelled(tree, 0)
    assert bar(tree, 1).find("attributes") is None and edits.origins(tree) == [0, None, 1]
    assert "bar 1" in done.said and "bar 2" in done.said


def test_bars_cannot_be_put_in_where_the_parts_hold_different_numbers_of_them():
    tree = score(FOUR, FOUR, parts=2)
    second = tree.getroot().findall("part")[1]
    second.remove(second.findall("measure")[1])
    with pytest.raises(Refused, match="different numbers of bars"):
        edits.apply(tree, {"op": "insert-bar", "measure": 0})


# ------------------------------------------------- time, clef, key at a bar


def test_a_time_signature_written_at_a_bar_changes_no_note_and_flags_what_no_longer_fits():
    tree = score(FOUR, FOUR, FOUR)
    before = [events(score(FOUR, FOUR, FOUR), k) for k in range(3)]
    done = edits.apply(tree, {"op": "time", "measure": 1, "beats": 3, "beat_type": 4})
    assert bar(tree, 1).findtext("attributes/time/beats") == "3"
    assert [f["measure"] for f in edits.flags(tree)] == [1, 2]
    assert "3/4" in done.said and "bar 2" in done.said
    assert [events(tree, k) for k in range(3)] == before


def test_a_whole_bar_rest_is_as_long_as_the_new_time_signature_makes_its_bar():
    tree = score(FOUR, note("bar", ticks=16), note("bar", ticks=16))
    edits.apply(tree, {"op": "time", "measure": 1, "beats": 6, "beat_type": 8})
    assert [bar(tree, k).findtext("note/duration") for k in (1, 2)] == ["12", "12"]
    assert edits.flags(tree) == []


def test_a_time_signature_replaces_the_one_the_bar_already_states():
    tree = score(FOUR, time=(4, 4))
    edits.apply(tree, {"op": "time", "measure": 0, "beats": 2, "beat_type": 2})
    assert len(bar(tree).findall("attributes/time")) == 1 and state(tree)["adds_up"]
    order = [c.tag for c in bar(tree).find("attributes")]
    assert order == ["divisions", "key", "time", "clef"]
    with pytest.raises(Refused, match="time signature"):
        edits.apply(tree, {"op": "time", "measure": 0, "beats": 4, "beat_type": 3})


def test_a_clef_written_at_a_bar_keeps_every_note_on_the_line_it_is_printed_on():
    """The engine read where the heads sit and named them under the wrong
    clef; the correction is the clef, and the heads stay where they are.
    The top line of a treble staff is F5 and of a bass staff A3."""
    tree = score(note("F5") + note("E4") + note("B4") + note("C4"), FOUR)
    done = edits.apply(tree, {"op": "clef", "part": "P1", "measure": 0, "sign": "F"})
    assert [p for p, _ in spelled(tree)] == ["A3", "G2", "D3", "E2"]
    assert [p for p, _ in spelled(tree, 1)] == ["E2", "F2", "G2", "A2"]
    assert bar(tree).findtext("attributes/clef/line") == "4" and "8 notes" in done.said


def test_a_clef_can_be_written_keeping_the_pitches_instead():
    tree = score(FOUR)
    edits.apply(tree, {"op": "clef", "part": "P1", "measure": 0, "sign": "F", "keep": "pitches"})
    assert spelled(tree) == spelled(score(FOUR))


def test_a_clef_changes_notes_only_as_far_as_the_staffs_next_clef():
    tree = score(FOUR, FOUR, FOUR)
    bar(tree, 2).insert(0, ET.fromstring(
        "<attributes><clef><sign>G</sign><line>2</line></clef></attributes>"))
    edits.apply(tree, {"op": "clef", "part": "P1", "measure": 1, "sign": "F"})
    assert spelled(tree, 0) == spelled(tree, 2) == spelled(score(FOUR))
    assert spelled(tree, 1)[0][0] == "E2"


def clefs(tree, part=0):
    """Every clef of a part as (bar index, sign, at the end of its bar)."""
    out = []
    for k, measure in enumerate(tree.getroot().findall("part")[part].findall("measure")):
        sounding = False
        for child in measure:
            if child.tag in ("note", "forward", "backup"):
                sounding = True
            for clef in child.findall("clef") if child.tag == "attributes" else ():
                later = list(measure)[list(measure).index(child) + 1:]
                out.append((k, clef.findtext("sign"), sounding and not any(
                    c.tag in ("note", "forward", "backup") for c in later)))
    return out


BASS_AT_THE_END = "<attributes><clef><sign>F</sign><line>4</line></clef></attributes>"


def test_a_clef_written_at_a_line_s_first_bar_replaces_the_one_read_at_the_end_of_the_line_before():
    """The owner's part, 2026-12-11: the reading put a bass clef after the last
    rest of the bar before a line (where the page shows the next line's clef
    in advance).  Treble written at the line's first bar left that bass clef
    in the file, and the page drew a bass clef and a treble clef on top of
    each other at the end of the line.  Both stand at the same moment: the
    one written replaces the one read."""
    tree = score(FOUR, note("bar", ticks=16), FOUR, FOUR)
    bar(tree, 1).append(ET.fromstring(BASS_AT_THE_END))
    done = edits.apply(tree, {"op": "clef", "part": "P1", "measure": 2, "sign": "G"})
    assert clefs(tree) == [(0, "G", False)]          # treble was in force already
    assert ("P1", 1) in done.bars and "bar 3" in done.said
    # The notes were read under the bass clef: they stay on their lines.
    assert [p for p, _ in spelled(tree, 2)] == ["A5", "B5", "C6", "D6"]
    assert spelled(tree, 0) == spelled(score(FOUR))


def test_a_clef_unlike_the_one_in_force_still_replaces_the_one_read_at_the_end_of_the_bar_before():
    tree = score(FOUR, note("bar", ticks=16), FOUR)
    bar(tree, 1).append(ET.fromstring(BASS_AT_THE_END))
    edits.apply(tree, {"op": "clef", "part": "P1", "measure": 2, "sign": "C"})
    assert clefs(tree) == [(0, "G", False), (2, "C", False)]


def test_writing_the_clef_already_in_force_writes_nothing():
    """The owner's part, 2026-12-11: treble written at a bar under a treble
    clef put a change from treble to treble on the page."""
    tree = score(FOUR, FOUR)
    done = edits.apply(tree, {"op": "clef", "part": "P1", "measure": 1, "sign": "G"})
    assert clefs(tree) == [(0, "G", False)]
    assert spelled(tree, 1) == spelled(score(FOUR)) and "already" in done.said
    assert bar(tree, 1).find("attributes") is None


def test_writing_the_clef_already_in_force_takes_out_a_change_that_now_says_nothing():
    tree = score(FOUR, FOUR, FOUR)
    bar(tree, 1).insert(0, ET.fromstring(BASS_AT_THE_END))
    edits.apply(tree, {"op": "clef", "part": "P1", "measure": 1, "sign": "G"})
    assert clefs(tree) == [(0, "G", False)]
    assert [p for p, _ in spelled(tree, 1)] == ["A5", "B5", "C6", "D6"]


def test_a_clef_written_before_the_same_clef_takes_out_the_one_that_no_longer_changes_anything():
    """In the owner's order: treble at the second bar of the line first, then
    at the first.  The treble at the second bar then follows a treble."""
    tree = score(FOUR, note("bar", ticks=16), FOUR, FOUR, FOUR)
    bar(tree, 1).append(ET.fromstring(BASS_AT_THE_END))
    edits.apply(tree, {"op": "clef", "part": "P1", "measure": 3, "sign": "G"})
    assert clefs(tree) == [(0, "G", False), (1, "F", True), (3, "G", False)]
    later = [spelled(tree, k) for k in (3, 4)]
    done = edits.apply(tree, {"op": "clef", "part": "P1", "measure": 2, "sign": "G"})
    assert clefs(tree) == [(0, "G", False)]
    assert ("P1", 3) in done.bars and "bar 4" in done.said
    assert [p for p, _ in spelled(tree, 2)] == ["A5", "B5", "C6", "D6"]
    assert [spelled(tree, k) for k in (3, 4)] == later      # already under the treble


def test_a_clef_the_reading_repeats_is_left_where_the_edit_does_not_change_its_meaning():
    """Ingest as is: a treble the reading states under a treble stays,
    unless the owner's edit is what made it say nothing."""
    tree = score(FOUR, FOUR, FOUR)
    bar(tree, 2).insert(0, ET.fromstring(
        "<attributes><clef><sign>G</sign><line>2</line></clef></attributes>"))
    edits.apply(tree, {"op": "clef", "part": "P1", "measure": 1, "sign": "G"})
    assert clefs(tree) == [(0, "G", False), (2, "G", False)]


def test_a_clef_in_the_middle_of_the_bar_before_is_not_replaced():
    tree = score(FOUR, note("C4") * 2 + BASS_AT_THE_END + note("C4") * 2, FOUR)
    edits.apply(tree, {"op": "clef", "part": "P1", "measure": 2, "sign": "C"})
    assert clefs(tree) == [(0, "G", False), (1, "F", False), (2, "C", False)]


def test_a_clef_written_at_the_first_bar_is_always_stated():
    tree = score(FOUR, FOUR)
    edits.apply(tree, {"op": "clef", "part": "P1", "measure": 0, "sign": "G"})
    assert clefs(tree) == [(0, "G", False)]


def test_a_clef_edit_is_undone_by_replaying_the_edits_before_it():
    """Undo replays the list from the saved version (`server.desk`)."""
    base = score(FOUR, note("bar", ticks=16), FOUR, FOUR)
    bar(base, 1).append(ET.fromstring(BASS_AT_THE_END))
    first = {"op": "clef", "part": "P1", "measure": 3, "sign": "G"}
    second = {"op": "clef", "part": "P1", "measure": 2, "sign": "G"}
    one, both = copy.deepcopy(base), copy.deepcopy(base)
    edits.apply(one, first)
    for op in (first, second):
        edits.apply(both, op)
    undone = copy.deepcopy(base)
    edits.apply(undone, first)
    assert ET.tostring(undone.getroot()) == ET.tostring(one.getroot())
    assert clefs(both) != clefs(one)


def test_a_percussion_clef_makes_pitched_notes_unpitched_where_they_sit_and_back():
    tree = score(note("C5") + note("G5") + note("F4") + note("rest"))
    edits.apply(tree, {"op": "clef", "part": "P1", "measure": 0, "sign": "percussion"})
    assert [p for p, _ in spelled(tree)] == ["x:C5", "x:G5", "x:F4", "rest"]
    edits.apply(tree, {"op": "clef", "part": "P1", "measure": 0, "sign": "G"})
    assert [p for p, _ in spelled(tree)] == ["C5", "G5", "F4", "rest"]


def test_a_key_written_at_a_bar_respells_notes_that_have_no_accidental_of_their_own():
    tree = score(note("F4") + note("C5", extra="<accidental>natural</accidental>") + note("C5")
                 + note("G4"), note("F4") * 4)
    done = edits.apply(tree, {"op": "key", "measure": 0, "fifths": 2})
    assert [p for p, _ in spelled(tree)] == ["F#4", "C5", "C5", "G4"]
    assert [p for p, _ in spelled(tree, 1)] == ["F#4"] * 4
    assert bar(tree).findtext("attributes/key/fifths") == "2" and "5 notes" in done.said


def test_a_key_can_be_written_without_touching_a_note_and_stops_at_the_next_key():
    tree = score(note("F4") * 4, note("F4") * 4)
    bar(tree, 1).insert(0, ET.fromstring("<attributes><key><fifths>0</fifths></key></attributes>"))
    edits.apply(tree, {"op": "key", "measure": 0, "fifths": -1, "respell": False})
    assert spelled(tree) == spelled(score(note("F4") * 4))
    edits.apply(tree, {"op": "key", "measure": 0, "fifths": 1})
    assert spelled(tree, 0)[0][0] == "F#4" and spelled(tree, 1)[0][0] == "F4"


# ------------------------------------------------- the record and the doubts


def test_the_record_names_every_bar_touched_as_it_was_and_as_it_is_and_no_other():
    parent = edits.finish(score(FOUR, FOUR, FOUR))
    tree = score(FOUR, FOUR, FOUR)
    ops = [{"op": "insert-bar", "measure": 0, "where": "after"},
           {"op": "move", "part": "P1", "measure": 3, "notes": [0], "steps": 1},
           {"op": "delete", "part": "P1", "measure": 3, "notes": [3]}]
    said = [edits.apply(tree, op).said for op in ops]
    made = edits.record(parent, tree, ops, said, "v1")
    assert made["parent"] == "v1" and [o["op"] for o in made["ops"]] == [
        "insert-bar", "move", "delete"]
    assert all(o["said"] for o in made["ops"])
    assert [(b["measure"], b["was"], b["number"]) for b in made["bars"]] == [
        (1, None, "2"), (3, 2, "4")]
    put_in, changed = made["bars"]
    assert put_in["before"] is None and put_in["after"] == ["rest bar"]
    assert changed["before"] == ["C4 quarter", "D4 quarter", "E4 quarter", "F4 quarter"]
    assert changed["after"] == ["D4 quarter", "D4 quarter", "E4 quarter"]
    assert not changed["adds_up"] and made["flags"][0]["measure"] == 3 and made["removed"] == []


def test_the_record_lists_a_bar_taken_out_by_where_it_was():
    parent = edits.finish(score(FOUR, FOUR, FOUR))
    tree = score(FOUR, FOUR, FOUR)
    ops = [{"op": "delete-bar", "measure": 1}]
    made = edits.record(parent, tree, ops, [edits.apply(tree, ops[0]).said])
    assert made["removed"] == [1] and made["bars"] == []


def test_a_bar_edited_and_edited_back_is_still_in_the_record_with_nothing_different():
    """The record is of what a person did, not a diff: the feedback system
    diffs the versions itself and must not be told a bar was never looked at."""
    parent = edits.finish(score(FOUR))
    tree = score(FOUR)
    ops = [{"op": "move", "part": "P1", "measure": 0, "notes": [0], "steps": 1},
           {"op": "move", "part": "P1", "measure": 0, "notes": [0], "steps": -1}]
    made = edits.record(parent, tree, ops, [edits.apply(tree, op).said for op in ops])
    assert made["bars"][0]["before"] == made["bars"][0]["after"]


def test_the_marks_an_edit_keeps_on_the_tree_are_not_in_the_file_written():
    tree = score(FOUR, FOUR)
    do(tree, "move", notes=[0], steps=1)
    assert bar(tree).get(edits.EDITED) == "1" and bar(tree, 1).get(edits.WAS) == "1"
    text = ET.tostring(edits.finish(tree).getroot(), encoding="unicode")
    assert "sheeets-" not in text


def test_doubts_follow_their_bars_when_bars_go_in_and_come_out():
    parent = edits.finish(score(FOUR, FOUR, FOUR, FOUR))
    tree = score(FOUR, FOUR, FOUR, FOUR)
    edits.apply(tree, {"op": "insert-bar", "measure": 0})
    edits.apply(tree, {"op": "delete-bar", "measure": 3})       # the bar that was bar 3
    doubts = [{"kind": "a", "part": "P1", "measure": 1, "number": "2"},
              {"kind": "b", "part": "P1", "measure": 2, "number": "3"},
              {"kind": "c", "part": "P1", "measure": 3, "number": "4"},
              {"kind": "d", "part": None, "measure": None, "number": None}]
    moved = edits.follow_doubts(doubts, parent, tree)
    assert [(d["measure"], d["number"]) for d in moved] == [
        (2, "3"), (None, None), (3, "4"), (None, None)]
    assert doubts[0]["measure"] == 1            # the list given is not changed


def test_doubts_stay_where_they_are_when_no_bar_moved():
    parent = edits.finish(score(FOUR, FOUR))
    tree = score(FOUR, FOUR)
    do(tree, "delete", notes=[0])
    doubts = [{"kind": "a", "part": "P1", "measure": 1, "number": "2"}]
    assert edits.follow_doubts(doubts, parent, tree) == doubts


def test_the_pages_of_the_scan_keep_their_bars_and_a_bar_put_in_joins_the_page_before_it():
    tree = score(FOUR, FOUR, FOUR, FOUR)
    pages = [{"page": 1, "first_measure": 0, "measures": 2},
             {"page": 2, "first_measure": 2, "measures": 2}]
    edits.apply(tree, {"op": "insert-bar", "measure": 1})
    edits.apply(tree, {"op": "delete-bar", "measure": 4})
    assert edits.spans(pages, tree) == [{"page": 1, "first_measure": 0, "measures": 3},
                                        {"page": 2, "first_measure": 3, "measures": 1}]
    assert [edits.scan_page(pages, tree, k) for k in range(4)] == [1, 1, 1, 2]


# ----------------------------------------------------- what a screen is sent


def test_every_bar_and_note_drawn_carries_an_id_that_says_where_it_is_in_the_file():
    tree = score(FOUR, FOUR, parts=2)
    drawn = edits.with_ids(tree)
    second = drawn.getroot().findall("part")[1].findall("measure")[1]
    assert second.get("id") == "m-1-1" and second.findall("note")[2].get("id") == "n-1-1-2"
    assert second.get(edits.WAS) is None and bar(tree).get(edits.WAS) == "0"
    assert bar(tree).get("id") is None          # the tree being edited is not marked with ids


def test_the_model_says_what_a_bar_is_read_under_and_whether_it_adds_up():
    tree = score(note("x:G5", "eighth", 2, head="x") + note("x:C5", "eighth", 2, chord=True)
                 + note("rest", "half", 12, dots=1), clef="percussion")
    (told,) = edits.model(tree)
    assert told["id"] == "m-0-0" and told["part"] == "P1" and told["time"] == [4, 4]
    assert told["clefs"] == {"1": ["percussion", 2, 0]} and told["tops"] == {"1": 38}
    assert not told["adds_up"] and told["length"] == "7/2" and told["expected"] == "4"
    first, second, third = told["events"]
    assert (first["id"], first["head"], first["unpitched"], first["position"]) == (
        "n-0-0-0", "x", True, 39)
    assert second["chord"] and second["onset"] == "0" and third["onset"] == "1/2"
    assert third["rest"] and third["dots"] == 1 and third["type"] == "half"


def test_the_model_can_be_asked_for_only_the_bars_on_a_page():
    tree = score(FOUR, FOUR, FOUR)
    assert [b["measure"] for b in edits.model(tree, {"m-0-1"})] == [1]


def test_the_top_line_of_each_clef_is_where_a_tap_on_the_staff_is_measured_from():
    name = lambda position: f"{edits.STEPS[position % 7]}{position // 7}"   # noqa: E731
    assert name(edits.top_line(("G", 2, 0))) == "F5"
    assert name(edits.top_line(("F", 4, 0))) == "A3"
    assert name(edits.top_line(("C", 3, 0))) == "G4"
    assert name(edits.top_line(("C", 4, 0))) == "E4"
    assert name(edits.top_line(("percussion", 2, 0))) == "F5"
    assert name(edits.top_line(("G", 2, -1))) == "F4"


def test_a_bar_with_no_time_signature_in_force_is_not_called_wrong():
    tree = ET.ElementTree(ET.fromstring(
        '<score-partwise><part id="P1"><measure number="1">' + FOUR + "</measure></part>"
        "</score-partwise>"))
    assert edits.flags(edits.begin(tree)) == []


def test_a_short_second_voice_beside_a_full_first_is_reported_and_not_flagged():
    """Engines write a second voice only as far as it has notes.  That is in
    every reading and is not a bar a person has to look at."""
    two = (FOUR + "<backup><duration>16</duration></backup>" + note("C3", "half", 8, voice="2"))
    told = state(score(two))
    assert told["adds_up"] and told["voices"] == [{"voice": "1", "length": "4"},
                                                   {"voice": "2", "length": "2"}]


def test_a_bar_written_again_does_not_say_the_words_over_it_again():
    """A tempo or a change of instrument is the place's, as a rehearsal
    letter is; a note edited in the bar leaves them where they are."""
    tree = score(FOUR, FOUR)
    bar(tree).insert(1, ET.fromstring(
        '<direction placement="above" id="text-tempo-1"><direction-type><words>rit.</words>'
        '</direction-type></direction>'))
    do(tree, "move", notes=[0], steps=1)
    assert len(bar(tree).findall("direction")) == 1
    do(tree, "duplicate-bar", measure=0)
    assert len(bar(tree, 0).findall("direction")) == 1
    assert bar(tree, 1).findall("direction") == []


# ------------------------------------------------- texts and fermatas


def direction(inner, **how):
    """One `<direction>` with these direction types in it."""
    how = {"placement": "above", **how}
    return ("<direction " + " ".join(f'{k}="{v}"' for k, v in how.items()) + ">"
            + "".join(f"<direction-type>{i}</direction-type>" for i in inner) + "</direction>")


def said(tree, index=0):
    return [(t["kind"], t["placement"], t["text"], t["note"]) for t in texts.listing(bar(tree, index))]


def test_a_text_is_written_at_the_head_of_the_bar_or_at_a_note_of_it():
    tree = score(FOUR, FOUR)
    done = do(tree, "text", text="  soft   mallets ", kind="expression", placement="below")
    assert done.said == "a text, \u201csoft mallets\u201d, written at bar 1"
    do(tree, "text", text="rit.", kind="tempo", note=2)
    do(tree, "text", text="B", kind="rehearsal")
    assert said(tree) == [("expression", "below", "soft mallets", None),
                          ("rehearsal", "above", "B", None), ("tempo", "above", "rit.", 2)]
    assert said(tree, 1) == []
    # the first note's place is the bar's head, and the attributes stay first
    do(tree, "text", text="dolce", note=0)
    assert said(tree)[2] == ("expression", "above", "dolce", None)
    assert bar(tree)[0].tag == "attributes"
    names = [d.get("id") for d in bar(tree).findall("direction") if d.get("id")]
    assert len(names) == len(set(names)) == 3


@pytest.mark.parametrize("typed, unit, dots, count, back", [
    ("Allegro 1/4 = 120", "quarter", 0, "120", "Allegro \u2669 = 120"),
    ("1/8. = 60", "eighth", 1, "60", "\u266a. = 60"),
    ("1/2=80-84 (in 2)", "half", 0, "80-84", "1/2 = 80-84 (in 2)"),
])
def test_a_metronome_mark_is_typed_in_the_line_and_read_back_the_same(typed, unit, dots, count, back):
    tree = score(FOUR)
    do(tree, "text", text=typed, kind="tempo")
    mark = bar(tree).find("direction/direction-type/metronome")
    assert (mark.findtext("beat-unit"), len(mark.findall("beat-unit-dot")),
            mark.findtext("per-minute")) == (unit, dots, count)
    assert said(tree) == [("tempo", "above", back, None)]
    with pytest.raises(Refused):        # typing what it says is no change
        do(tree, "text", index=0, text=back)


def test_a_bar_number_or_a_metre_in_words_is_no_metronome_mark():
    tree = score(FOUR)
    do(tree, "text", text="3/4 = 1 bar", kind="expression")
    do(tree, "text", text="11/4 = 120", kind="expression")
    assert bar(tree).find(".//metronome") is None


def test_a_text_said_differently_keeps_how_it_is_set():
    tree = score(direction(['<words font-style="italic" font-size="9">cresc. moto</words>'],
                           id="text-expression-1") + FOUR)
    do(tree, "text", index=0, text="cresc. molto")
    words = bar(tree).find("direction/direction-type/words")
    assert (words.text, words.get("font-style"), words.get("font-size")) == (
        "cresc. molto", "italic", "9")
    done = do(tree, "text", index=0, placement="below")
    assert done.said == "\u201ccresc. molto\u201d put below the staff in bar 1"
    assert bar(tree).find("direction/direction-type/words") is words
    assert "made a tempo" in do(tree, "text", index=0, kind="tempo").said
    assert said(tree) == [("tempo", "below", "cresc. molto", None)]


def test_a_text_is_moved_to_another_bar_and_taken_out():
    tree = score(FOUR, FOUR + "", FOUR)
    do(tree, "text", text="C", kind="rehearsal")
    done = do(tree, "text", index=0, to=2)
    assert done.said == "\u201cC\u201d moved from bar 1 to bar 3"
    assert done.bars == [("P1", 0), ("P1", 2)]
    assert said(tree) == [] and said(tree, 2) == [("rehearsal", "above", "C", None)]
    assert "taken out of bar 3" in do(tree, "text", measure=2, index=0, remove=True).said
    assert said(tree, 2) == []


def test_a_new_text_stands_under_a_movements_heading_and_a_dynamic_is_no_text():
    heading = direction(["<words>II. Adagio</words>"], id="movement-title-1")
    tree = score(heading + direction(["<dynamics><p/></dynamics>"], placement="below") + FOUR)
    title = front_matter.TITLE_ID
    bar(tree).find("direction").set("id", f"{title}1")
    assert said(tree) == []
    do(tree, "text", text="Slow", kind="tempo")
    order = [(d.get("id") or "") for d in bar(tree).findall("direction")]
    assert order[0].startswith("text-tempo-") and order[1].startswith(title)


@pytest.mark.parametrize("fields", [
    {"text": "   "}, {"text": "x" * 201}, {"text": "x", "kind": "lyric"},
    {"text": "x", "placement": "left"}, {"text": "x", "note": 9}, {"text": "x", "staff": 2},
    {"index": 0, "text": "x"}, {"index": 0, "remove": True}, {"text": 5}, {"text": "x", "measure": 7},
])
def test_a_text_that_cannot_be_written_is_refused(fields):
    with pytest.raises(Refused):
        do(score(FOUR), "text", **fields)


def test_a_fermata_is_set_over_a_note_a_chord_or_a_rest_once_and_cleared():
    tree = score(note("C4", "half", 8) + note("E4", "half", 8, chord=True) + note("rest", "half", 8),
                 note("bar", ticks=16))
    assert do(tree, "fermata", notes=[1, 2]).said == "2 fermatas written in bar 1"
    do(tree, "fermata", notes=[0, 1])                          # again: still one
    assert len(bar(tree).findall(".//fermata")) == 2
    assert bar(tree).find("note/notations/fermata") is not None
    do(tree, "fermata", measure=1, notes=[0])
    assert edits.model(tree)[1]["events"][0]["fermata"] is True
    do(tree, "fermata", notes=[0, 2], on=False)
    assert bar(tree).findall(".//fermata") == [] and bar(tree).findall(".//notations") == []
    assert [e["fermata"] for e in edits.model(tree)[0]["events"]] == [False] * 3


def test_the_record_says_a_text_and_a_fermata_as_they_were_and_are():
    parent = edits.finish(score(FOUR))
    tree = edits.begin(copy.deepcopy(parent))
    ops = [{"op": "text", "part": "P1", "measure": 0, "text": "rit.", "kind": "tempo"},
           {"op": "fermata", "part": "P1", "measure": 0, "notes": [3]}]
    made = edits.record(parent, tree, ops, [edits.apply(tree, op).said for op in ops])
    one = made["bars"][0]
    assert set(one["after"]) - set(one["before"]) == {"F4 quarter fermata"}
    assert set(one["stated"]) - set(one["stated_before"]) == {"tempo above: rit."}


LASTS = ('<direction placement="above" id="text-tempo-1"><direction-type><words>rit.</words>'
         '</direction-type><direction-type><dashes type="start" number="1"/></direction-type>'
         "</direction>")
ENDS = ('<direction placement="above" id="text-tempo-2"><direction-type>'
        '<dashes type="stop" number="1"/></direction-type></direction>')


def lines(tree):
    return [(m.get("number"), mark.get("type")) for m in tree.getroot().iter("measure")
            for mark in m.iter("dashes")]


def test_the_dashed_line_after_a_text_is_no_text_and_stays_when_it_is_said_differently():
    tree = score(LASTS + FOUR, FOUR + ENDS, FOUR)
    assert said(tree) == [("tempo", "above", "rit.", None)] and said(tree, 1) == []
    do(tree, "text", index=0, text="rall.")
    do(tree, "text", index=0, text="rall. 1/4 = 50")
    assert lines(tree) == [("1", "start"), ("2", "stop")]
    do(tree, "text", index=0, text="R", kind="rehearsal")
    assert lines(tree) == []


def test_a_dashed_line_goes_with_its_text_and_not_behind_where_it_ends():
    tree = score(LASTS + FOUR, FOUR, FOUR + ENDS, FOUR)
    do(tree, "text", index=0, to=1)
    assert lines(tree) == [("2", "start"), ("3", "stop")]
    other = copy.deepcopy(tree)
    do(tree, "text", measure=1, index=0, to=3)
    assert lines(tree) == [] and said(tree, 3) == [("tempo", "above", "rit.", None)]
    do(other, "text", measure=1, index=0, remove=True)
    assert lines(other) == []


def dashed(tree, index):
    return edits.model(tree, {f"m-0-{index}"})[0].get("dashed")


def test_a_bar_says_the_dashed_lines_that_begin_or_end_in_it_and_whose_they_are():
    """The owner could not find what drew "poco accel. - - -" over bars 184
    to 187, nor take it out (2026-12-11): the bar that holds only the end must
    say whose line it is."""
    tree = score(LASTS + FOUR, FOUR, FOUR + ENDS, LASTS + FOUR + ENDS)
    line = {"from": 0, "i": 0, "text": "rit.", "to": 2}
    assert dashed(tree, 0) == [line] and dashed(tree, 2) == [line]
    assert dashed(tree, 1) is None
    assert dashed(tree, 3) == [{"from": 3, "i": 0, "text": "rit.", "to": 3}]


def test_a_line_that_nothing_ends_is_said_to_end_nowhere():
    tree = score(LASTS + FOUR, FOUR)
    assert dashed(tree, 0) == [{"from": 0, "i": 0, "text": "rit.", "to": None}]


def test_a_kept_bar_says_again_what_the_text_of_its_line_says_now():
    tree = score(LASTS + FOUR, FOUR + ENDS)
    kept: dict = {}
    edits.model(tree, {"m-0-1"}, kept)
    do(tree, "text", index=0, text="molto rall.")
    assert edits.model(tree, {"m-0-1"}, kept)[0]["dashed"][0]["text"] == "molto rall."


def test_a_bold_text_with_a_line_is_taken_out_with_the_end_in_a_later_bar_and_no_other():
    words = ('<direction placement="above" id="text-tempo-1"><direction-type><words font-weight="bold" '
             'font-style="normal">poco accel.</words></direction-type><direction-type>'
             '<dashes type="start" number="1" /></direction-type></direction>')
    tree = score(words + FOUR, FOUR, FOUR + ENDS, LASTS + FOUR + ENDS)
    assert said(tree) == [("tempo", "above", "poco accel.", None)]
    do(tree, "text", index=0, remove=True)
    assert said(tree) == [] and lines(tree) == [("4", "start"), ("4", "stop")]


def test_the_line_after_a_text_is_made_to_end_elsewhere_taken_out_and_written_again():
    tree = score(LASTS + FOUR, FOUR, FOUR + ENDS, FOUR)
    do(tree, "text", index=0, line=3)
    assert lines(tree) == [("1", "start"), ("4", "stop")]
    stop = next(d for d in bar(tree, 3).findall("direction"))
    assert stop.get("id", "").startswith("text-tempo-") and list(bar(tree, 3))[-1] is stop
    do(tree, "text", index=0, line=0)
    assert lines(tree) == [("1", "start"), ("1", "stop")]
    assert [c.tag for c in bar(tree, 0)][-1] == "direction"      # after the notes it lasts over
    do(tree, "text", index=0, line=None)
    assert lines(tree) == [] and said(tree) == [("tempo", "above", "rit.", None)]
    do(tree, "text", index=0, line=1)
    assert lines(tree) == [("1", "start"), ("2", "stop")] and dashed(tree, 1)[0]["text"] == "rit."


@pytest.mark.parametrize("fields", [{"line": None}, {"line": 5}, {"line": -1}, {"line": True}])
def test_a_line_that_cannot_be_is_refused(fields):
    tree = score(FOUR, FOUR + '<direction placement="above"><direction-type><words>poco</words>'
                 '</direction-type></direction>')
    with pytest.raises(Refused):
        do(tree, "text", measure=1, index=0, **fields)
    do(tree, "text", measure=1, index=0, line=1)
    with pytest.raises(Refused):
        do(tree, "text", measure=1, index=0, line=0)          # before its text
    with pytest.raises(Refused):
        do(tree, "text", measure=1, index=0, line=1)          # there already


def test_a_bar_taken_out_gives_the_end_of_a_dashed_line_to_the_bar_before():
    tree = score(LASTS + FOUR, FOUR, ENDS + FOUR, FOUR)
    edits.apply(tree, {"op": "delete-bar", "part": "P1", "measure": 2})
    assert lines(tree) == [("1", "start"), ("2", "stop")]
    edits.apply(tree, {"op": "delete-bar", "part": "P1", "measure": 0})
    assert lines(tree) == []
