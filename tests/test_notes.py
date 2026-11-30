"""Music as notes, and counting how far two readings of it agree."""

from fractions import Fraction
from xml.etree import ElementTree as ET

from sheeets import notes


def note(step="C", octave=4, duration=4, alter=0, chord=False, staff=None, voice=1,
         rest=False, bar_rest=False):
    parts = ["<note>"]
    if chord:
        parts.append("<chord/>")
    if rest or bar_rest:
        parts.append('<rest measure="yes"/>' if bar_rest else "<rest/>")
    else:
        parts.append(f"<pitch><step>{step}</step>"
                     + (f"<alter>{alter}</alter>" if alter else "")
                     + f"<octave>{octave}</octave></pitch>")
    parts.append(f"<duration>{duration}</duration><voice>{voice}</voice>")
    if staff:
        parts.append(f"<staff>{staff}</staff>")
    parts.append("</note>")
    return "".join(parts)


def score(*parts, divisions=4, attributes=""):
    """Each part is a list of measures; each measure a string of elements."""
    body = []
    for n, measures in enumerate(parts, start=1):
        inner = []
        for index, content in enumerate(measures):
            head = (f"<attributes><divisions>{divisions}</divisions>{attributes}</attributes>"
                    if index == 0 else "")
            inner.append(f'<measure number="{index + 1}">{head}{content}</measure>')
        body.append(f'<part id="P{n}">{"".join(inner)}</part>')
    return ET.ElementTree(ET.fromstring(
        f"<score-partwise>{''.join(body)}</score-partwise>"))


def test_a_chord_shares_its_onset_and_a_backup_starts_the_bar_again():
    tree = score([
        note("C", 4, 8) + note("E", 4, 8, chord=True) + note("G", 4, 8)
        + "<backup><duration>16</duration></backup>" + note("C", 3, 16, voice=2)
    ])
    bar = notes.staves(tree)[0].bars[0]
    assert [(e.pitch, e.onset, e.duration) for e in bar.notes] == [
        ("C3", 0, 4), ("C4", 0, 2), ("E4", 0, 2), ("G4", 2, 2)]


def test_the_voice_a_note_was_put_in_is_not_music():
    """Two readings of one bar routinely differ in which voice they chose and
    in how they moved the cursor, and are still the same bar."""
    one = score([note("C", 4, 8) + note("D", 4, 8)])
    # The same two half notes at twice the divisions, the second written first.
    two = score(["<forward><duration>16</duration></forward>" + note("D", 4, 16, voice=2)
                 + "<backup><duration>32</duration></backup>" + note("C", 4, 16)],
                divisions=8)
    assert notes.compare_trees(one, two).total.f1 == 1.0


def test_a_piano_is_two_lines_of_music_and_a_note_in_the_wrong_hand_is_wrong():
    right = score([note("C", 5, 16, staff=1) + "<backup><duration>16</duration></backup>"
                   + note("C", 3, 16, staff=2, voice=2)],
                  attributes="<staves>2</staves>")
    wrong = score([note("C", 5, 16, staff=1) + "<backup><duration>16</duration></backup>"
                   + note("C", 3, 16, staff=1, voice=2)],
                  attributes="<staves>2</staves>")
    assert len(notes.staves(right)) == 2
    result = notes.compare_trees(right, wrong)
    assert result.total.truth == 2 and result.total.exact == 1


def test_a_wrong_pitch_in_a_bar_that_adds_up_is_counted():
    """The point of the module: this bar passes every arithmetic check there
    is, and one note in four is wrong."""
    truth = score([note("C") + note("D") + note("E") + note("F")])
    read = score([note("C") + note("D") + note("E") + note("G")])
    total = notes.compare_trees(truth, read).total
    assert (total.truth, total.exact, total.bars_exact) == (4, 3, 0)


def test_a_wrong_length_keeps_its_pitch_and_onset():
    truth = score([note("C", duration=8) + note("D", duration=8)])
    read = score([note("C", duration=8) + note("D", duration=4)])
    total = notes.compare_trees(truth, read).total
    assert total.exact == 1 and total.pitch_onset == 2


def test_a_dropped_bar_costs_that_bar_and_not_every_bar_after_it():
    bars = [note(step) + note(step, 5) + note(step) + note(step, 5) for step in "CDEFGAB"]
    truth = score(bars)
    read = score(bars[:3] + bars[4:])
    result = notes.compare_trees(truth, read)
    assert result.total.bars_missing == 1
    assert result.total.exact == 4 * 6


def test_bars_are_lined_up_through_the_whole_system():
    """One staff of a score is all rests, so on its own it cannot say which bar
    went missing.  The staff above it can, and a bar is a column."""
    tune = [note(step) + note(step, 5) + note(step) + note(step, 5) for step in "CDEFGAB"]
    resting = [note(bar_rest=True, duration=16)] * 6 + [note("C", 2, 16)]
    truth = score(tune, resting)
    read = score(tune[:2] + tune[3:], resting[:2] + resting[3:])
    result = notes.compare_trees(truth, read)
    assert result.total.exact == 4 * 6 + 1
    assert result.by_staff[1].bars_missing == 1


def test_a_multi_measure_rest_is_already_written_out_and_is_not_counted_twice():
    """MusicXML writes a rest of N bars as N measures with a mark on the
    first.  Adding N-1 bars for the mark, which the first version did, turned
    the publisher's timpani part from 257 bars into 346."""
    rest = note(bar_rest=True, duration=16)
    part = score([
        "<attributes><measure-style><multiple-rest>3</multiple-rest></measure-style>"
        "</attributes>" + rest, rest, rest, note("C", 4, 16),
    ])
    bars = notes.staves(part)[0].bars
    assert len(bars) == 4
    assert [b.span for b in bars] == [3, 1, 1, 1]


def test_what_is_in_force_is_remembered_from_bar_to_bar():
    tree = score([note("F", alter=1), note("F", alter=1)],
                 attributes="<key><fifths>2</fifths></key><time><beats>3</beats>"
                            "<beat-type>4</beat-type></time>"
                            "<clef><sign>F</sign><line>4</line></clef>")
    second = notes.staves(tree)[0].bars[1]
    assert (second.key, second.time, second.clef) == (2, (3, 4), "F4")
    assert second.notes[0].pitch == "F#4"


def test_a_whole_bar_rest_is_an_empty_bar_whatever_length_was_written_on_it():
    a = score([note(bar_rest=True, duration=16)])
    b = score([note(bar_rest=True, duration=24)])
    assert notes.staves(a)[0].bars[0].events == notes.staves(b)[0].bars[0].events == []


def test_onsets_are_exact_fractions_not_floats():
    tree = score([note("C", duration=1) + note("D", duration=1) + note("E", duration=1)],
                 divisions=3)
    assert [e.onset for e in notes.staves(tree)[0].bars[0].notes] == [
        0, Fraction(1, 3), Fraction(2, 3)]


def test_unpitched_notes_can_be_named_by_their_lines_for_pairing_and_the_bars_given_are_left_alone():
    """Pairing only.  One bar of an engraved drum-kit piece, written as
    pitches under a misread clef, shared no note with the other engine's
    unpitched bars and was paired with a bar six further on."""
    drum = ("<note><unpitched><display-step>C</display-step><display-octave>5"
            "</display-octave></unpitched><duration>4</duration><voice>1</voice></note>")
    bars = [s.bars for s in notes.staves(score([drum + note("D", 5)]))]
    named = notes.unpitched_as_pitches(bars)
    assert [e.pitch for e in named[0][0].notes] == ["C5", "D5"]
    assert [e.pitch for e in bars[0][0].notes] == ["x:C5", "D5"]
    assert notes.pair_bars(named, named) == [(0, 0)]


def _tuplet_note(step, duration, value, actual, normal, chord=False):
    return (f"<note><pitch><step>{step}</step><octave>4</octave></pitch><duration>{duration}"
            f"</duration><voice>1</voice><type>{value}</type><time-modification><actual-notes>"
            f"{actual}</actual-notes><normal-notes>{normal}</normal-notes></time-modification></note>")


def test_a_septuplet_a_key_rounds_to_its_divisions_is_held_at_its_exact_length():
    """A key exported at 480 to the quarter cannot hold seven in the time of
    four: three quarters and an eighth come out 274, 274, 274 and 137 ticks,
    one short of a half note, and the next group starts a tick early.  A
    reading that writes the tuplet exactly could then never be scored right
    (a vibraphone piece of the engraved percussion: 64 notes in 8 bars).
    For scoring only; the trees given are not changed."""
    group = "".join(_tuplet_note(s, 274, "quarter", 7, 4) for s in "CDE") \
        + _tuplet_note("F", 137, "eighth", 7, 4)
    tree = score([group + group + "<backup><duration>1918</duration></backup>"
                  + note("G", duration=1920, voice=2)], divisions=480)
    before = ET.tostring(tree.getroot())
    exact = notes.exact_tuplets(tree)
    events = notes.staves(exact)[0].bars[0].notes
    seventh = Fraction(2, 7)
    assert sorted((e.onset, e.duration) for e in events if e.pitch != "G4") == [
        (k * 2 + n * seventh, length * seventh)
        for k in range(2) for n, length in ((0, 2), (2, 2), (4, 2), (6, 1))]
    assert [(e.onset, e.duration) for e in events if e.pitch == "G4"] == [(0, 4)]
    assert ET.tostring(tree.getroot()) == before


def test_a_tuplet_whose_written_length_is_not_its_printed_value_is_left_as_written():
    """Only rounding is undone: a note a whole tick or more from what its
    value and ratio spell is somebody's reading, not a key's rounding."""
    tree = score([_tuplet_note("C", 2, "eighth", 3, 2) + _tuplet_note("D", 1, "eighth", 3, 2)
                  + _tuplet_note("E", 1, "eighth", 3, 2)], divisions=3)
    events = notes.staves(notes.exact_tuplets(tree))[0].bars[0].notes
    assert [(e.onset, e.duration) for e in events] == [
        (0, Fraction(2, 3)), (Fraction(2, 3), Fraction(1, 3)), (1, Fraction(1, 3))]


def _drum(step, octave, duration=4, head=None, chord=False):
    return ("<note>" + ("<chord/>" if chord else "")
            + f"<unpitched><display-step>{step}</display-step><display-octave>{octave}"
            f"</display-octave></unpitched><duration>{duration}</duration><voice>1</voice>"
            + (f"<notehead>{head}</notehead>" if head else "") + "</note>")


def test_a_notehead_is_not_part_of_what_makes_a_note_right():
    """The count of notes right stays what it was: a note is its time, its
    length and its line.  On the 14 unpitched pieces of the engraved
    percussion set 126 x-heads written plain counted right, and must go on
    counting so, or no earlier figure could be compared with a later one."""
    key = score([_drum("G", 5, head="x") + _drum("C", 5) + _drum("G", 5, head="x")
                 + _drum("C", 5)])
    read = score([_drum("G", 5) + _drum("C", 5) + _drum("G", 5, head="x") + _drum("C", 5)])
    assert notes.compare_trees(key, read).total.exact == 4


def test_the_noteheads_of_the_notes_counted_right_are_tallied_when_asked():
    """Opt-in: `head_tally` holds each note right in time, length and line to
    its notehead, as (key's shape, file's shape).  No `<notehead>` is an
    ordinary head.  On the 14 unpitched pieces of the engraved percussion set
    (2026-11-14) about 276 of 8,032 notes right by the count had the wrong
    head, and nothing measured it.  A note the count has wrong has no head
    to tally."""
    key = score([_drum("G", 5, head="x") + _drum("C", 5) + _drum("G", 5, head="x")
                 + _drum("E", 5, head="diamond")])
    read = score([_drum("G", 5) + _drum("C", 5) + _drum("G", 5, head="x")
                  + _drum("F", 5, head="diamond")])
    truth, reading = notes.staves(key), notes.staves(read)
    tally = notes.head_tally(truth, reading)
    assert tally == {("x", "normal"): 1, ("normal", "normal"): 1, ("x", "x"): 1}
    assert notes.head_tally(truth, reading, notes.compare(truth, reading)) == tally


def test_two_notes_at_one_time_and_place_are_tallied_with_the_same_shape_first():
    """A chord of two heads on one line (a hand on each of two drums the key
    writes on one line) is two notes with the same time, length and place;
    each of the file's heads pairs with a key's of its own shape before any
    other, so that the order they were written in does not make a right
    head wrong."""
    key = score([_drum("G", 5, head="x") + _drum("G", 5, chord=True)])
    read = score([_drum("G", 5) + _drum("G", 5, head="x", chord=True)])
    assert notes.head_tally(notes.staves(key), notes.staves(read)) == {
        ("x", "x"): 1, ("normal", "normal"): 1}


def _roll(step="C", octave=5, duration=4, strokes=0):
    """An unpitched note with `strokes` across its stem (a single tremolo)."""
    return ("<note>" + f"<unpitched><display-step>{step}</display-step><display-octave>{octave}"
            f"</display-octave></unpitched><duration>{duration}</duration><voice>1</voice>"
            + (f'<notations><ornaments><tremolo type="single">{strokes}</tremolo></ornaments>'
               "</notations>" if strokes else "") + "</note>")


def test_a_roll_is_not_part_of_what_makes_a_note_right():
    """A note is its time, its length and its line, rolled or not: the figures
    of every set before 2026-11-14 were counted so, and no file then had a
    single tremolo mark."""
    key = score([_roll(strokes=1) + _roll() + _roll(strokes=3) + _roll()])
    read = score([_roll() + _roll() + _roll(strokes=3) + _roll(strokes=1)])
    assert notes.compare_trees(key, read).total.exact == 4


def test_the_rolls_of_the_notes_counted_right_are_tallied_when_asked():
    """Opt-in: `roll_tally` holds each note right in time, length and line to
    its strokes, as (key's, file's); none is 0.  159 notes of the engraved
    percussion keys carry a roll and no file had one (2026-11-14).  A note the
    count has wrong is not tallied."""
    key = score([_roll(strokes=1) + _roll() + _roll(strokes=3) + _roll("E", strokes=1)])
    read = score([_roll() + _roll() + _roll(strokes=3) + _roll("F", strokes=1)])
    truth, reading = notes.staves(key), notes.staves(read)
    tally = notes.roll_tally(truth, reading)
    assert tally == {(1, 0): 1, (0, 0): 1, (3, 3): 1}
    assert notes.roll_tally(truth, reading, notes.compare(truth, reading)) == tally
