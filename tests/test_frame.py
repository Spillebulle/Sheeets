"""The frame a bar is written in, set to what the page prints.

No engine here: the MusicXML and the `.reading.json` are built in each test,
shaped the way Copisteria writes them.  Every count in a docstring is from
`NOTES.md`, "The frame: time, clefs, tuplets and the main reading
(2026-11-12)".
"""

from xml.etree import ElementTree as ET

import pytest

from sheeets import frame
from sheeets.transcribe import PageRead

DIVISIONS = 2   # an eighth is 1


def _note(duration=1, value="eighth", dots=0, tuplet=None, rest=False, staff=None, chord=False,
          voice=1, whole_bar=False):
    return ("<note>" + ("<chord/>" if chord else "")
            + (('<rest measure="yes"/>' if whole_bar else "<rest/>") if rest
               else "<pitch><step>C</step><octave>5</octave></pitch>")
            + f"<duration>{duration}</duration><voice>{voice}</voice>"
            + (f"<type>{value}</type>" if value else "") + "<dot/>" * dots
            + (f"<time-modification><actual-notes>{tuplet}</actual-notes>"
               f"<normal-notes>2</normal-notes></time-modification>" if tuplet else "")
            + (f"<staff>{staff}</staff>" if staff else "")
            + ('<notations><tuplet type="start"/></notations>' if tuplet else "") + "</note>")


def _forward(duration):
    return f"<forward><duration>{duration}</duration></forward>"


def _backup(duration):
    return f"<backup><duration>{duration}</duration></backup>"


def _time(beats, kind, shown=True):
    return (f'<time{"" if shown else " print-object=" + chr(34) + "no" + chr(34)}>'
            f"<beats>{beats}</beats><beat-type>{kind}</beat-type></time>")


def _score(*parts, staves=1, time=(4, 4)):
    """Each part a list of measures; a measure is its notes, or (attributes,
    notes) where the bar states something."""
    body = []
    for n, measures in enumerate(parts, start=1):
        inner = []
        for i, m in enumerate(measures):
            said, notes = m if isinstance(m, tuple) else ("", m)
            head = f"<divisions>{DIVISIONS}</divisions>" if i == 0 else ""
            if i == 0 and time and "<time" not in said:
                said = _time(*time) + said
            if i == 0 and staves > 1:
                said += f"<staves>{staves}</staves>"
            attributes = f"<attributes>{head}{said}</attributes>" if head or said else ""
            inner.append(f'<measure number="{i + 1}">{attributes}{notes}</measure>')
        body.append(f'<part id="P{n}">{"".join(inner)}</part>')
    return ET.ElementTree(ET.fromstring(
        '<score-partwise version="4.0"><part-list>'
        + "".join(f'<score-part id="P{n}"><part-name>P{n}</part-name></score-part>'
                  for n in range(1, len(parts) + 1))
        + "</part-list>" + "".join(body) + "</score-partwise>"))


def _seen(value="eighth", rest=False):
    return {"real": {"det": 1.0, "p": 1.0},
            "cls": {"v": f"{'rest' if rest else 'note'}_{value}", "p": 1.0,
                    "det": f"{'rest' if rest else 'note'}_{value}"}}


def _mark(cls, det=1.0, real=1.0, read_as=None):
    return {"real": {"det": det, "p": real}, "cls": {"v": read_as or cls, "p": 1.0, "det": cls}}


def _reading(*lines, staves=None, systems=None):
    """Each line a list of bars, each bar a list of tokens, in Copisteria's
    order (system, staff, bar); the clef head is read on a line's first bar."""
    tokens, i = {}, 0
    for bars in lines:
        for b, bar in enumerate(bars):
            tokens[str(i)] = {"cls": {"v": "measure", "p": 1.0},
                              "clef": {"v": "G2" if b == 0 else None}}
            i += 1
            for token in bar:
                tokens[str(i)] = token
                i += 1
    return {"tokens": tokens, "staves": len(lines) if staves is None else staves,
            "systems": len(lines) if systems is None else systems}


def _one_page(count):
    return [PageRead(page=1, first_measure=0, measures=count, parts=1)]


def _times(tree, part=0):
    out = []
    for index, measure in enumerate(tree.getroot().findall("part")[part].findall("measure")):
        for node in measure.findall("attributes/time"):
            out.append((index, int(node.findtext("beats")), int(node.findtext("beat-type")),
                        node.get("print-object") != "no"))
    return out


def _shape(measure):
    return [(e.tag, int(e.findtext("duration"))) for e in measure
            if e.tag in ("note", "forward", "backup")]


def _measure(tree, index, part=0):
    return tree.getroot().findall("part")[part].findall("measure")[index]


# Seven eighths written out to 4/4: the notes as read, and a gap to fill the bar.
PADDED = _note() * 4 + _forward(1) + _note() * 3
SEVEN = [_seen()] * 7
EIGHT = _note() * 8


def test_a_time_signature_the_page_prints_replaces_the_files_and_the_gaps_come_out():
    """A marimba piece changes to 7/8 at the head of a page.  Copisteria's
    detector saw 7/8 on both staves (0.99), its reading said 7/8 (0.9996), and
    its writer, which settles a page's opening metre by how the bars fit, wrote
    4/4 and stretched every bar to it with gaps between the notes.  Measured
    against the keys (2026-11-12): 18 bars rewritten clean and 18 photocopied,
    17 and 17 of them better, 1 and 1 an empty bar, none worse; 139 and 134
    notes.  No other stretch of another length on the 45 pieces, the 16
    generated cases or the 100 real piano systems."""
    tree = _score([(_time(4, 4), PADDED), PADDED, PADDED])
    reading = _reading([[_mark("meterSig_7_8")] + SEVEN, SEVEN, SEVEN])
    found = frame.as_printed(tree, _one_page(3), {1: reading})
    assert _times(tree) == [(0, 7, 8, True)]
    for index in range(3):
        assert _shape(_measure(tree, index)) == [("note", 1)] * 7
    assert [(d["kind"], d["measure"], bool(d["resolved"])) for d in found] == [
        ("printed-signature", 0, True), (frame.KIND, 0, True), (frame.KIND, 1, True),
        (frame.KIND, 2, True)]
    assert "4/4" in found[0]["detail"] and "7/8" in found[0]["detail"]
    assert found[1]["part"] == "P1" and found[1]["number"] == "1"


def test_each_voice_is_closed_up_and_the_way_back_between_them_is_as_long_as_the_bar():
    two = PADDED + _backup(8) + "".join(
        _note(voice=5, staff=2) for _ in range(3)) + _forward(1) + "".join(
        _note(voice=5, staff=2) for _ in range(4))
    tree = _score([two, two], staves=2)
    bar = [_mark("meterSig_7_8")] + SEVEN
    reading = _reading([bar, SEVEN], [bar, SEVEN], systems=1)
    frame.as_printed(tree, _one_page(2), {1: reading})
    assert _shape(_measure(tree, 1)) == [("note", 1)] * 7 + [("backup", 7)] + [("note", 1)] * 7


def test_a_printed_signature_the_bars_do_not_spell_out_changes_nothing():
    """The bars are the second witness.  Where the page's metre is another
    length from the file's, it is taken only if more than half the bars with
    notes, read plainly, add up to it; a 7/8 seen over bars that are full 4/4
    with no gap in them is a doubt for `printed_signature_doubts`, as before."""
    tree = _score([EIGHT, EIGHT, EIGHT])
    reading = _reading([[_mark("meterSig_7_8")] + [_seen()] * 8, [_seen()] * 8, [_seen()] * 8])
    assert frame.as_printed(tree, _one_page(3), {1: reading}) == []
    assert _times(tree) == [(0, 4, 4, True)]


def test_a_bar_already_the_printed_length_speaks_for_the_printed_metre():
    seven = _note() * 7
    tree = _score([seven, seven, PADDED])
    reading = _reading([[_mark("meterSig_7_8")] + SEVEN, SEVEN, SEVEN])
    found = frame.as_printed(tree, _one_page(3), {1: reading})
    assert _times(tree) == [(0, 7, 8, True)]
    assert [d["measure"] for d in found if d["kind"] == frame.KIND] == [2]


def test_a_bar_that_does_not_close_up_to_the_printed_metre_is_left_as_it_was():
    odd = _note() * 4 + _forward(1) + _note() * 2   # six eighths and a gap
    tree = _score([PADDED, PADDED, odd])
    reading = _reading([[_mark("meterSig_7_8")] + SEVEN, SEVEN, [_seen()] * 6])
    found = frame.as_printed(tree, _one_page(3), {1: reading})
    assert _times(tree) == [(0, 7, 8, True)]
    assert _shape(_measure(tree, 2))[4] == ("forward", 1)
    assert [d["measure"] for d in found if d["kind"] == frame.KIND] == [0, 1]


def test_the_same_length_under_another_name_is_renamed_and_no_note_is_touched():
    """6/8 written, unprinted, at the head of a page where 3/4 is in force
    (48 bars of one marimba piece), and 2/2 where the page prints 4/4 (6 bars
    of a timpani piece): both right by the key, no note changed."""
    six = _note() * 6
    tree = _score([(_time(3, 4), six), six, (_time(6, 8, shown=False), six), six], time=None)
    reading = _reading([[_mark("meterSig_3_4")] + [_seen()] * 6, [_seen()] * 6],
                       [[_seen()] * 6, [_seen()] * 6])
    found = frame.as_printed(tree, _one_page(4), {1: reading})
    assert _times(tree) == [(0, 3, 4, True), (2, 3, 4, False)]
    assert [(d["kind"], d["measure"]) for d in found] == [("printed-signature", 2)]
    assert "6/8" in found[0]["detail"] and "3/4" in found[0]["detail"]
    assert _shape(_measure(tree, 2)) == [("note", 1)] * 6


def test_the_metre_comes_back_where_the_page_prints_the_old_one_again():
    """The file never needed the 4/4 the page prints later: it had 4/4
    throughout.  Once the stretch before is in 7/8 it does, and it is put in,
    printed, at the bar the page prints it in."""
    tree = _score([PADDED, PADDED, PADDED, EIGHT])
    reading = _reading([[_mark("meterSig_7_8")] + SEVEN, SEVEN, SEVEN,
                        [_mark("meterSig_4_4")] + [_seen()] * 8])
    found = frame.as_printed(tree, _one_page(4), {1: reading})
    assert _times(tree) == [(0, 7, 8, True), (3, 4, 4, True)]
    assert _shape(_measure(tree, 3)) == [("note", 1)] * 8
    assert [d["measure"] for d in found if d["kind"] == "printed-signature"] == [0, 3]


def test_a_signature_at_the_end_of_a_line_is_for_the_next_bar():
    """A change at a line break is announced after the last note of the line
    before.  Taken for that bar's own it would put one bar in the new metre."""
    tree = _score([EIGHT, PADDED, PADDED, PADDED])
    reading = _reading([[_seen()] * 8 + [_mark("meterSig_7_8")]],
                       [[_mark("meterSig_7_8")] + SEVEN, SEVEN, SEVEN])
    frame.as_printed(tree, _one_page(4), {1: reading})
    assert _times(tree) == [(0, 4, 4, True), (1, 7, 8, True)]
    assert _shape(_measure(tree, 0)) == [("note", 1)] * 8


def test_a_signature_in_an_empty_bar_before_the_same_one_is_the_announcement():
    """The last bar of the 7/8 stretch is empty and holds only the 4/4 that
    announces the next line.  Read as that bar's own it ended the stretch a
    bar early (measured: bar 55 of the marimba piece)."""
    empty = _note(8, value=None, rest=True, whole_bar=True)
    tree = _score([PADDED, PADDED, PADDED, empty, EIGHT])
    reading = _reading([[_mark("meterSig_7_8")] + SEVEN, SEVEN, SEVEN, [_mark("meterSig_4_4")]],
                       [[_mark("meterSig_4_4")] + [_seen()] * 8])
    frame.as_printed(tree, _one_page(5), {1: reading})
    assert _times(tree) == [(0, 7, 8, True), (4, 4, 4, True)]
    assert _shape(_measure(tree, 3)) == [("note", 7)]


def _bar_rest(ticks):
    return _note(ticks, value=None, rest=True, whole_bar=True)


def test_a_signature_over_a_bars_rest_is_that_bars_and_the_rest_takes_its_length():
    """A part counting rests through changes of metre: 2/4 printed over a
    bar's rest in 3/4, then 3/4 again.  The detector boxed the 2/4 at 0.98
    and the reader kept it, but its bar held only the rest's sign
    (`mRest_measure`), which counted as nothing, so the signature was
    "unknown" and the file kept 3/4.  On the clean pictures of the backup's
    drawn pieces (2026-12-10) that was 10 of the 25 changes the detector saw
    at 0.5 or more and the file did not have, on 6 pieces."""
    six = _note() * 6
    tree = _score([(_time(3, 4), six), _bar_rest(6), six], time=None)
    reading = _reading([[_mark("meterSig_3_4")] + [_seen()] * 6,
                        [_mark("meterSig_2_4"), _mark("mRest_measure")],
                        [_mark("meterSig_3_4")] + [_seen()] * 6])
    found = frame.as_printed(tree, _one_page(3), {1: reading})
    assert _times(tree) == [(0, 3, 4, True), (1, 2, 4, True), (2, 3, 4, True)]
    assert _shape(_measure(tree, 1)) == [("note", 4)]
    assert _shape(_measure(tree, 2)) == [("note", 1)] * 6
    rest = [d for d in found if d["kind"] == frame.KIND]
    assert [d["measure"] for d in rest] == [1] and "bar's rest" in rest[0]["detail"]


def test_a_signature_after_a_bars_rest_at_the_end_of_a_line_is_for_the_next_bar():
    """The 2/4 a line ends with, after its last bar's rest, announces the next
    line; the bar's rest stays in the old metre."""
    six = _note() * 6
    tree = _score([(_time(3, 4), six), _bar_rest(6), _bar_rest(6)], time=None)
    reading = _reading([[_mark("meterSig_3_4")] + [_seen()] * 6,
                        [_mark("mRest_measure"), _mark("meterSig_2_4")]],
                       [[_mark("meterSig_2_4"), _mark("multiRest")]])
    frame.as_printed(tree, _one_page(3), {1: reading})
    assert _times(tree) == [(0, 3, 4, True), (2, 2, 4, True)]
    assert _shape(_measure(tree, 1)) == [("note", 6)]
    assert _shape(_measure(tree, 2)) == [("note", 4)]


def test_a_signature_hardly_seen_leaves_the_metre_from_there_unknown():
    """A 6/4 boxed at 0.49 over a bar's rest, kept by the reader; the writer
    wrote the bar 6/4, as printed.  Skipped as unseen, the 4/4 of the bar
    before was carried over it, and once bars of rest could be set that made
    the bar 4/4 (one piece of the backup, clean picture; a 9/8 at 0.49 the
    same way).  On the engraved sets the faint sighting changed no page."""
    tree = _score([(_time(4, 4), EIGHT), (_time(6, 4), _bar_rest(12)), (_time(4, 4), EIGHT)],
                  time=None)
    reading = _reading([[_mark("meterSig_4_4")] + [_seen()] * 8,
                        [_mark("meterSig_6_4", det=0.49), _mark("mRest_measure")],
                        [_mark("meterSig_4_4")] + [_seen()] * 8])
    assert frame.as_printed(tree, _one_page(3), {1: reading}) == []
    assert _times(tree) == [(0, 4, 4, True), (1, 6, 4, True), (2, 4, 4, True)]


def _boxed(token, box):
    return {**token, "box": list(box)}


def test_a_signature_standing_level_with_no_barline_is_not_the_staffs():
    """A real scan's circled rehearsal number over a multi-bar rest was boxed
    `meterSig_2_2` at 0.81; counted as the rest bar's own it renamed the 4/4
    there (2026-12-10).  It stood wholly over the staff, level with none of
    the barlines of its bar or the bars beside it.  The same 2/4 on the staff
    is taken."""
    staff = (300, 1000, 320, 1080)            # a barline: the staff's height
    for top, taken in ((880, False), (1002, True)):
        tree = _score([(_time(4, 4), EIGHT), _bar_rest(8), EIGHT], time=None)
        sign = _boxed(_mark("meterSig_2_2"), (500, top, 560, top + 80))
        reading = _reading([[_mark("meterSig_4_4")] + [_seen()] * 8
                            + [_boxed(_mark("barLine_single"), staff)],
                            [sign, _mark("mRest_measure"), _boxed(_mark("barLine_single"), staff)],
                            [_mark("meterSig_4_4")] + [_seen()] * 8])
        frame.as_printed(tree, _one_page(3), {1: reading})
        assert ((1, 2, 2, True) in _times(tree)) is taken


def test_a_signature_after_a_multi_bar_rest_is_for_the_next_printed_bar_not_the_rests_second():
    """A rest of 3 bars ends page 1 with a 5/8 printed after it for page 2.
    The rest is three measures of the file and one printed bar; taken as the
    next measure's, the 5/8 went onto the rest's second measure and made two
    bars of 4/4 rest 5/8 (seven, on one clean picture, 2026-12-10)."""
    five = _note() * 5
    tree = _score([(_time(4, 4), EIGHT), _bar_rest(8), _bar_rest(8), _bar_rest(8),
                   (_time(5, 8), five), five], time=None)
    tree.getroot().find("part").findall("measure")[1].insert(
        0, ET.fromstring('<attributes><measure-style><multiple-rest>3</multiple-rest>'
                         '</measure-style></attributes>'))
    spans = [PageRead(page=1, first_measure=0, measures=4, parts=1),
             PageRead(page=2, first_measure=4, measures=2, parts=1)]
    page1 = _reading([[_mark("meterSig_4_4")] + [_seen()] * 8,
                      [_mark("multiRest"), _mark("meterSig_5_8")]])
    page2 = _reading([[_mark("meterSig_5_8")] + [_seen()] * 5, [_seen()] * 5])
    frame.as_printed(tree, spans, {1: page1, 2: page2})
    assert _times(tree) == [(0, 4, 4, True), (4, 5, 8, True)]
    assert [_shape(_measure(tree, i)) for i in (1, 2, 3)] == [[("note", 8)]] * 3


def test_a_signature_hardly_seen_gives_way_to_one_surely_seen_for_the_same_bar():
    """A 4/4 seen at 0.88 after the last note of a line and again, at 0.21,
    at the head of the next: the bar is 4/4.  Taking the faint one for
    "unknown" lost a 4/4 the file needed (one picture, 2026-12-10)."""
    tree = _score([(_time(2, 2), EIGHT), EIGHT, EIGHT], time=None)
    reading = _reading([[_mark("meterSig_2_2")] + [_seen()] * 8,
                        [_seen()] * 8 + [_mark("meterSig_4_4", det=0.88)]],
                       [[_mark("meterSig_4_4", det=0.21)] + [_seen()] * 8])
    frame.as_printed(tree, _one_page(3), {1: reading})
    assert _times(tree) == [(0, 2, 2, True), (2, 4, 4, True)]


def test_a_rests_sign_the_reader_did_not_keep_does_not_hold_the_bar():
    """A line's head on a picture: clef, a `multiRest` boxed at 0.33 that the
    reader put at 0.31, the line's double barline, a 4/4 and the notes.  The
    rest's sign counted as the bar's music, so the 4/4 fell between music and
    the bar's metre was unknown: a 4/4 the file needed was not written (one
    picture, 2026-12-10).  Kept by the reader, the same sign would hold the
    bar and the 4/4 is between music."""
    for real, written in ((0.31, True), (1.0, False)):
        tree = _score([(_time(2, 2), EIGHT), EIGHT], time=None)
        reading = _reading([[_mark("meterSig_2_2")] + [_seen()] * 8],
                           [[_mark("multiRest", det=0.33, real=real), _mark("barLine_double"),
                             _mark("meterSig_4_4")] + [_seen()] * 8])
        frame.as_printed(tree, _one_page(2), {1: reading})
        assert ((1, 4, 4, True) in _times(tree)) is written


def test_a_stretch_of_rest_not_written_as_bars_rests_changes_nothing():
    """Only a bar's rest fills any metre.  A bar with a plain rest and a gap,
    or nothing but a gap, says nothing for a metre of another length."""
    six = _note() * 6
    for bar in (_note(2, value="quarter", rest=True) + _forward(4), _forward(6)):
        tree = _score([(_time(3, 4), six), bar, six], time=None)
        reading = _reading([[_mark("meterSig_3_4")] + [_seen()] * 6,
                            [_mark("meterSig_2_4"), _mark("mRest_measure")],
                            [_mark("meterSig_3_4")] + [_seen()] * 6])
        frame.as_printed(tree, _one_page(3), {1: reading})
        assert _times(tree) == [(0, 3, 4, True)]


def test_a_signature_seen_on_one_staff_of_two_changes_nothing():
    """Every staff of a system prints the signature.  One staff alone is a
    misread digit or a fingering: 8 of the 8 unclear sightings on the
    benchmark were on a page the reading had otherwise right."""
    two = PADDED + _backup(8) + "".join(_note(voice=5, staff=2) for _ in range(8))
    tree = _score([two, two], staves=2)
    reading = _reading([[_mark("meterSig_7_8")] + SEVEN, SEVEN],
                       [[_seen()] * 8, [_seen()] * 8], systems=1)
    assert frame.as_printed(tree, _one_page(2), {1: reading}) == []
    assert _times(tree) == [(0, 4, 4, True)]


def test_a_signature_hardly_seen_or_set_aside_changes_nothing():
    for mark in (_mark("meterSig_7_8", det=0.4), _mark("meterSig_7_8", real=0.2)):
        tree = _score([PADDED, PADDED])
        reading = _reading([[mark] + SEVEN, SEVEN])
        assert frame.as_printed(tree, _one_page(2), {1: reading}) == []
        assert _times(tree) == [(0, 4, 4, True)]


def test_the_detectors_class_is_what_was_seen_not_what_the_reading_made_of_it():
    """The announcement at the foot of the page before was detected 7/8 and
    read as 9/8 (0.67 and 0.56); the detector's class is the sighting."""
    tree = _score([PADDED, PADDED])
    reading = _reading([[_mark("meterSig_7_8", read_as="meterSig_9_8")] + SEVEN, SEVEN])
    frame.as_printed(tree, _one_page(2), {1: reading})
    assert _times(tree) == [(0, 7, 8, True)]


def test_every_part_of_a_score_takes_the_printed_metre():
    tree = _score([PADDED, PADDED], [PADDED, PADDED])
    bar = [_mark("meterSig_7_8")] + SEVEN
    reading = _reading([bar, SEVEN], [bar, SEVEN], systems=1)
    found = frame.as_printed(tree, _one_page(2), {1: reading})
    assert _times(tree, 0) == _times(tree, 1) == [(0, 7, 8, True)]
    assert sorted((d["part"], d["measure"]) for d in found if d["kind"] == frame.KIND) == [
        ("P1", 0), ("P1", 1), ("P2", 0), ("P2", 1)]


def test_a_page_whose_reading_does_not_line_up_changes_nothing_and_forgets_the_metre():
    """The reading is used only where its lines hold exactly the file's bars
    (`witness.tokens_by_bar`).  Past a page that does not, what the page
    prints is not known until it prints a signature again."""
    tree = _score([PADDED, PADDED, PADDED, PADDED])
    spans = [PageRead(page=1, first_measure=0, measures=2, parts=1),
             PageRead(page=2, first_measure=2, measures=2, parts=1)]
    good = _reading([[_mark("meterSig_7_8")] + SEVEN, SEVEN])
    short = _reading([SEVEN])
    frame.as_printed(tree, spans, {1: good, 2: short})
    assert _times(tree) == [(0, 7, 8, True), (2, 4, 4, False)]
    assert _shape(_measure(tree, 2))[4] == ("forward", 1)
    tree = _score([PADDED, PADDED])
    assert frame.as_printed(tree, _one_page(2), {}) == []


# A sixteenth is not in whole divisions here, so these use eighths and quarters.
def _plain_bar_as_triplets():
    """Two quarters, then three eighths written as a triplet and a gap after
    them where the page prints three plain eighths and a fourth."""
    return (_note(2, "quarter") * 2 + _note(1, tuplet=3) * 2 + _note(0, tuplet=3)
            + _forward(1) + _note())


def test_a_tuplet_the_page_does_not_print_is_written_plain_when_that_fills_the_bar():
    """Copisteria's rhythm decode makes a tuplet of plain notes, and a gap to
    make up the time, where nothing on the page prints one.  Taken out only
    when no tuplet number or bracket was detected in the bar at any confidence
    and the notes at their printed values, with no gap, fill the bar exactly.
    Measured against the keys (2026-11-12): 7 bars clean and 4 photocopied on
    engraved percussion, 1 on real piano, 12 of 12 better; 71, 59 and 1
    notes.  Nothing on the generated cases, whose triplets are printed."""
    tree = _score([EIGHT, _plain_bar_as_triplets()])
    reading = _reading([[_seen()] * 8, [_seen("quarter")] * 2 + [_seen()] * 4])
    found = frame.as_printed(tree, _one_page(2), {1: reading})
    bar = _measure(tree, 1)
    assert _shape(bar) == [("note", 2)] * 2 + [("note", 1)] * 4
    assert bar.find("note/time-modification") is None and bar.find("note/notations") is None
    assert [(d["kind"], d["measure"], d["part"], bool(d["resolved"])) for d in found] == [
        (frame.KIND, 1, "P1", True)]
    assert "tuplet" in found[0]["detail"]


def test_a_tuplet_whose_number_was_seen_is_kept():
    for sign in (_mark("tupletNum"), _mark("tuplet_3", det=0.2, real=0.1)):
        tree = _score([EIGHT, _plain_bar_as_triplets()])
        reading = _reading([[_seen()] * 8, [_seen("quarter")] * 2 + [sign] + [_seen()] * 4])
        assert frame.as_printed(tree, _one_page(2), {1: reading}) == []
        assert _measure(tree, 1).find("note/time-modification") is not None


def test_an_unprinted_tuplet_is_kept_when_plain_values_do_not_fill_the_bar():
    """Real music leaves the 3 off after the first bars.  A true triplet's
    notes at their plain values overrun the bar, so the arithmetic refuses:
    of the 29 clean bars with a tuplet written and no sign seen, 7 are
    rewritten and the 4 the key has right are not among them."""
    triplets = _note(2, "quarter") * 2 + (_note(1, tuplet=3) * 2 + _note(0, tuplet=3)) * 2
    tree = _score([EIGHT, triplets])
    reading = _reading([[_seen()] * 8, [_seen("quarter")] * 2 + [_seen()] * 6])
    assert frame.as_printed(tree, _one_page(2), {1: reading}) == []
    assert _measure(tree, 1).find("note/time-modification") is not None


def test_a_gap_alone_is_never_taken_out_under_the_metre_the_file_already_has():
    """A voice that enters late is written with a gap before it.  Gaps come
    out only under a metre the page prints and the file lacked, or with a
    tuplet nothing printed."""
    late = _note(2, "quarter") * 2 + _forward(2) + _note(2, "quarter")
    tree = _score([EIGHT, late])
    reading = _reading([[_seen()] * 8, [_seen("quarter")] * 3])
    assert frame.as_printed(tree, _one_page(2), {1: reading}) == []
    assert _shape(_measure(tree, 1))[2] == ("forward", 2)


# ---------------------------------------------------------------------- clefs


def _p(step, octave, alter=None, accidental=None, staff=None, duration=2):
    return ("<note><pitch>" + f"<step>{step}</step>"
            + (f"<alter>{alter}</alter>" if alter is not None else "")
            + f"<octave>{octave}</octave></pitch><duration>{duration}</duration><voice>1</voice>"
            + "<type>quarter</type>"
            + (f"<accidental>{accidental}</accidental>" if accidental else "")
            + (f"<staff>{staff}</staff>" if staff else "") + "</note>")


def _clef(sign, line, number=None):
    return (f'<clef{"" if number is None else f" number={chr(34)}{number}{chr(34)}"}>'
            f"<sign>{sign}</sign><line>{line}</line></clef>")


def _pitches(tree, index, part=0):
    out = []
    for n in _measure(tree, index, part).findall("note"):
        p = n.find("pitch")
        if p is not None:
            alter = p.findtext("alter")
            out.append(p.findtext("step") + {"1": "#", "-1": "b"}.get(alter or "", "")
                       + p.findtext("octave"))
    return out


def _clefs(tree, part=0):
    return [(index, c.findtext("sign") + c.findtext("line"))
            for index, measure in enumerate(tree.getroot().findall("part")[part].findall("measure"))
            for c in measure.findall("attributes/clef")]


TREBLE = _p("G", 4) * 4          # second line, four times
Q = [_seen("quarter")] * 4


def test_a_clef_seen_at_the_head_of_a_line_and_not_written_moves_the_notes_under_it():
    """Two xylophone pieces change to a baritone clef (F on the middle line)
    for two bars, twice.  The detector saw each clef (0.82 to 0.91 at the head
    of a line; 0.57 to 0.79 after the last note of the bar before); the
    reading's bar head said the treble clef went on, and the file was written
    in it: 28 notes of each piece a tenth too high.  Measured against the keys
    (2026-11-12), every clef seen before a bar's first note or after its last
    at 0.5 or more that the file contradicts: 15 sightings on engraved
    percussion (4 changes of clef, clean and photocopied), 2 on real piano,
    1 on a quartet page; the page's clef was the key's in all 18.  The second
    line of a treble staff is G4; of a baritone staff, D3."""
    tree = _score([(_clef("G", 2), TREBLE), TREBLE, TREBLE, TREBLE])
    reading = _reading([[_mark("clef_G2")] + Q, Q],
                       [[_mark("clef_F3", det=0.82)] + Q, Q + [_mark("clef_G2")]])
    found = frame.as_printed(tree, _one_page(4), {1: reading})
    assert [_pitches(tree, k)[0] for k in range(4)] == ["G4", "G4", "D3", "D3"]
    assert _clefs(tree) == [(0, "G2"), (2, "F3")]
    assert [(d["kind"], d["measure"], d["part"], bool(d["resolved"])) for d in found] == [
        (frame.KIND, 2, "P1", True), (frame.KIND, 3, "P1", True)]
    assert "clef" in found[0]["detail"]


def test_the_files_clef_is_written_back_where_the_page_goes_back_to_it():
    tree = _score([(_clef("G", 2), TREBLE), TREBLE, TREBLE, TREBLE])
    reading = _reading([[_mark("clef_G2")] + Q, Q + [_mark("clef_F3")], Q + [_mark("clef_G2")], Q])
    frame.as_printed(tree, _one_page(4), {1: reading})
    assert [_pitches(tree, k)[0] for k in range(4)] == ["G4", "G4", "D3", "G4"]
    assert _clefs(tree) == [(0, "G2"), (2, "F3"), (3, "G2")]


def test_the_last_clef_before_the_first_note_is_the_one_in_force():
    """A marimba piece opens its lower staff with a treble clef and a bass
    clef straight after it, before any note.  Taking the first clef of a line
    for the line's would have been the one wrong sighting on the benchmark."""
    bass = _p("D", 3) * 4
    tree = _score([(_clef("F", 4), bass), bass])
    reading = _reading([[_mark("clef_G2"), _mark("clef_F4")] + Q, Q])
    assert frame.as_printed(tree, _one_page(2), {1: reading}) == []
    assert _pitches(tree, 0)[0] == "D3"


def test_a_clef_between_the_notes_of_a_bar_changes_nothing_until_the_next_clef_is_seen():
    """Where in the bar a clef between notes takes effect is not known from
    the order of the tokens, so that bar and those after it are left alone
    until a clef is seen again at a bar's edge."""
    tree = _score([(_clef("G", 2), TREBLE), TREBLE, TREBLE])
    reading = _reading([[_mark("clef_G2")] + Q[:2] + [_mark("clef_F3")] + Q[2:], Q],
                       [[_mark("clef_F3")] + Q])
    frame.as_printed(tree, _one_page(3), {1: reading})
    assert [_pitches(tree, k)[0] for k in range(3)] == ["G4", "G4", "D3"]


def test_a_faint_clef_a_percussion_clef_and_a_clef_in_an_empty_bar_change_nothing():
    """A percussion clef has no pitches to move notes to.  A clef in a bar
    with nothing else read may stand at either end of it (a cello's tenor clef
    in an empty bar of a quartet page was for the bar after)."""
    for line in ([[_mark("clef_F3", det=0.4)] + Q, Q, Q],
                 [[_mark("clef_perc")] + Q, Q, Q],
                 [[_mark("clef_G2")] + Q, [_mark("clef_F3")], Q]):
        tree = _score([(_clef("G", 2), TREBLE), TREBLE, TREBLE])
        assert frame.as_printed(tree, _one_page(3), {1: _reading(line)}) == []
        assert [_pitches(tree, k)[0] for k in range(3)] == ["G4"] * 3


def test_a_moved_note_takes_the_key_signature_of_its_new_line_and_keeps_a_printed_accidental():
    """One flat.  Under the treble clef the middle line is B flat by the key;
    under the bass clef it is D, which the key leaves alone, and the space
    above it is E.  A sharp printed before a note is printed whatever the
    clef, and holds for the same line later in the bar."""
    notes = (_p("B", 4, alter=-1) + _p("C", 5, alter=1, accidental="sharp")
             + _p("C", 5, alter=1) + _p("G", 4))
    tree = _score([("<key><fifths>-1</fifths></key>" + _clef("G", 2), notes)])
    reading = _reading([[_mark("clef_F4")] + Q])
    frame.as_printed(tree, _one_page(1), {1: reading})
    assert _pitches(tree, 0) == ["D3", "E#3", "E#3", "Bb2"]


def test_only_the_staff_whose_clef_was_seen_is_moved():
    both = _p("G", 4, staff=1) * 4 + _backup(8) + _p("G", 4, staff=2) * 4
    tree = _score([(_clef("G", 2, 1) + _clef("G", 2, 2), both), both], staves=2)
    reading = _reading([[_mark("clef_G2")] + Q, Q], [[_mark("clef_F4")] + Q, Q], systems=1)
    found = frame.as_printed(tree, _one_page(2), {1: reading})
    assert _pitches(tree, 0) == ["G4"] * 4 + ["B2"] * 4
    assert {d["staff"] for d in found} == {2}
    assert ET.tostring(_measure(tree, 0)).count(b"<clef") == 2


def test_a_bar_where_the_file_changes_clef_itself_is_left_alone():
    changing = _p("G", 4) * 2 + "<attributes>" + _clef("F", 4) + "</attributes>" + _p("B", 2) * 2
    tree = _score([(_clef("G", 2), changing)])
    reading = _reading([[_mark("clef_F4")] + Q])
    assert frame.as_printed(tree, _one_page(1), {1: reading}) == []


def _at(token, top, bottom, left=300):
    """The token with the box of its detection (`rhythm.boxed`)."""
    return {**token, "box": [left, top, left + 40, bottom]}


def _bass_line(*clefs):
    """One bar of a bass staff whose lines run from 380 to 440 down the page."""
    return [list(clefs) + [_at(_seen("quarter"), 395, 415, left=400 + 100 * k) for k in range(4)]]


def _rest_and_clef(clef, clef_x):
    """A bar of whole rest, its sign from 300 to 340, and a clef."""
    return [_at(_mark("mRest_measure"), 400, 410), _at(_mark(clef), 380, 440, left=clef_x)]


def test_a_clef_right_of_a_bars_rest_is_the_next_bars():
    """The change of clef that matters most to a percussionist: after the rest
    in which the player walks to the next instrument.  Copisteria saw every
    one (0.93 to 0.99) and wrote none, having no note to hang it on, so the
    notes up to the line's end were read under the old clef (2027-01-01)."""
    tree = _score([(_clef("G", 2), TREBLE), TREBLE, TREBLE, TREBLE])
    reading = _reading([[_mark("clef_G2")] + Q, _rest_and_clef("clef_F4", 360), Q, Q])
    found = frame.as_printed(tree, _one_page(4), {1: reading})
    assert [_pitches(tree, k)[0] for k in range(4)] == ["G4", "G4", "B2", "B2"]
    assert _clefs(tree) == [(0, "G2"), (2, "F4")]
    assert [d["measure"] for d in found] == [2, 3]


def test_a_clef_left_of_a_bars_rest_is_that_bars():
    tree = _score([(_clef("G", 2), TREBLE), TREBLE, TREBLE])
    reading = _reading([[_mark("clef_G2")] + Q, _rest_and_clef("clef_F4", 240), Q])
    frame.as_printed(tree, _one_page(3), {1: reading})
    assert _clefs(tree) == [(0, "G2"), (1, "F4")]


def _unpitched(step, octave, tie=""):
    return (f"<note><unpitched><display-step>{step}</display-step><display-octave>{octave}"
            f"</display-octave></unpitched><duration>2</duration>{tie}<voice>1</voice>"
            "<type>quarter</type></note>")


def test_from_drums_to_a_pitched_instrument_the_notes_get_their_pitches():
    """A percussion clef, a bar's rest with a treble clef after it, and the
    xylophone: its notes came as places on a drum staff, and the flat printed
    by the first of them was lost."""
    drums, xylophone = _unpitched("F", 4) * 4, _unpitched("B", 4) * 4
    tree = _score([("<clef><sign>percussion</sign></clef>", drums), drums, xylophone, xylophone])
    heads = [{**_at(_seen("quarter"), 400, 415, left=500 + 100 * k), "pos": {"v": "0"}}
             for k in range(4)]
    flat = _at(_mark("accid_flat"), 383, 417, left=455)
    reading = _reading([[_mark("clef_perc")] + Q, _rest_and_clef("clef_G2", 360), [flat] + heads, Q])
    found = frame.as_printed(tree, _one_page(4), {1: reading})
    assert _pitches(tree, 0) == [] and _pitches(tree, 2) == ["Bb4"] * 4
    assert _pitches(tree, 3) == ["B4"] * 4                      # no flat in the next bar
    signs = [n.findtext("accidental") for n in _measure(tree, 2).findall("note")]
    assert signs == ["flat", None, None, None]
    assert _measure(tree, 2).findtext("attributes/clef/sign") == "G"
    assert "percussion clef" in found[0]["detail"] and found[0]["resolved"]


def test_from_a_pitched_instrument_to_drums_the_notes_lose_their_pitches():
    tree = _score([(_clef("G", 2), TREBLE), TREBLE, _p("B", 4, -1, "flat") * 4])
    reading = _reading([[_mark("clef_G2")] + Q, _rest_and_clef("clef_perc", 360), Q])
    frame.as_printed(tree, _one_page(3), {1: reading})
    last = _measure(tree, 2)
    assert last.findtext("attributes/clef/sign") == "percussion"
    assert [n.findtext("unpitched/display-step") for n in last.findall("note")] == ["B"] * 4
    assert last.find(".//accidental") is None and last.find(".//pitch") is None


@pytest.mark.parametrize("shape", [True, False])
def test_a_percussion_clef_boxed_without_being_sure_counts_where_it_has_the_shape(shape):
    """0.75 between two bars of a timpani part, and the cymbal after it was
    a B with no question at it (2027-01-01)."""
    tree = _score([(_clef("G", 2), TREBLE), TREBLE, _p("B", 4) * 4])
    barline = {**_mark("barLine_single"), **({"drums": True} if shape else {})}
    clef = _at(_mark("clef_perc", det=0.75), 380, 440, left=360)
    reading = _reading([[_mark("clef_G2")] + Q, [_at(_mark("mRest_measure"), 400, 410), clef, barline], Q])
    frame.as_printed(tree, _one_page(3), {1: reading})
    assert _pitches(tree, 2) == ([] if shape else ["B4"] * 4)


def test_a_clef_standing_on_another_line_of_the_page_is_not_this_staffs():
    """A piano system cut from a page with the top of the next system in the
    picture (6621051_p7-s1, the 2026-11-13 test hundred): the detector saw the
    lower staff's bass clef (0.98, 382 to 442 down the page) and then the next
    system's treble clef (0.99, 562 to 648), and the reading put both at the
    head of the lower staff's first bar.  "The last clef before the first
    note" moved two bars of right notes to the treble clef: 16 notes of 16
    lost, the only bars `clefs_as_printed` made worse on 400 real piano
    systems (5 better, 1 the same).  Of the clefs seen after the first of a
    line on those systems, 119 overlap it by three quarters of a height or
    more and 24 by nothing; on engraved music all 27 overlap fully.  The clef
    that is not level with the staff's notes is not used, and where it is
    another clef than the file's it is said."""
    bass = _p("D", 3) * 4
    tree = _score([(_clef("F", 4), bass), bass])
    reading = _reading(_bass_line(_at(_mark("clef_F4", det=0.98), 382, 442, left=160),
                                  _at(_mark("clef_G2", det=0.99), 562, 648, left=190))
                       + [[_at(_seen("quarter"), 395, 415, left=900 + 100 * k) for k in range(4)]])
    found = frame.as_printed(tree, _one_page(2), {1: reading})
    assert [_pitches(tree, k)[0] for k in range(2)] == ["D3", "D3"]
    assert _clefs(tree) == [(0, "F4")]
    assert [(d["kind"], d["measure"], d["resolved"]) for d in found] == [
        ("detections-differ", 0, "")]
    assert "treble clef" in found[0]["detail"] and "nothing was changed" in found[0]["detail"]
    assert found[0]["suggestions"]


def test_of_two_clefs_not_level_with_each_other_the_one_by_the_notes_is_the_staffs():
    """The other way up: 23 of the 24 clefs that are not level are the clef of
    the staff above, cut off by the top of the picture and seen first.  The
    staff's own clef is the one its notes stand by, wherever it comes in the
    order, so a clef the file lacks is still set."""
    tree = _score([(_clef("G", 2), TREBLE)])
    reading = _reading(_bass_line(_at(_mark("clef_G2"), 0, 90, left=160),
                                  _at(_mark("clef_F4"), 382, 442, left=165)))
    found = frame.as_printed(tree, _one_page(1), {1: reading})
    assert _pitches(tree, 0)[0] == "B2"
    assert [(d["kind"], d["resolved"]) for d in found] == [(frame.KIND, frame.MOVED)]


def test_a_change_of_clef_level_with_the_staff_is_set_as_before():
    tree = _score([(_clef("F", 4), _p("D", 3) * 4)])
    reading = _reading(_bass_line(_at(_mark("clef_F4"), 382, 442, left=160),
                                  _at(_mark("clef_G2"), 360, 470, left=210)))
    frame.as_printed(tree, _one_page(1), {1: reading})
    assert _pitches(tree, 0)[0] == "B4"


def test_clefs_not_level_with_no_note_to_say_which_is_the_staffs_change_nothing():
    """The notes of the line are what says which clef is the staff's; with no
    box on any of them neither clef is used."""
    tree = _score([(_clef("F", 4), _p("D", 3) * 4)])
    reading = _reading([[_at(_mark("clef_F4"), 382, 442, left=160),
                         _at(_mark("clef_G2"), 562, 648, left=190)] + Q])
    frame.as_printed(tree, _one_page(1), {1: reading})
    assert _pitches(tree, 0)[0] == "D3"


def test_set_frame_hands_the_frame_the_boxes_of_the_detections(tmp_path):
    """Whether a clef stands on the staff is known from where its box is, and
    the boxes are in `pages/pageNNN.dets_*.json`, not in the reading:
    `set_frame` joins them (`rhythm.load`) before the frame is set.  Without
    them the frame is set from the reading alone, as it was."""
    import json

    from sheeets import two_engines

    bass = _p("D", 3) * 4
    reading = _reading(_bass_line(_at(_mark("clef_F4", det=0.98), 382, 442, left=160),
                                  _at(_mark("clef_G2", det=0.99), 562, 648, left=190)))
    dets = [{"cls": "measure", "xyxy": [0, 0, 0, 0]}] * len(reading["tokens"])
    bare = {}
    for key, token in reading["tokens"].items():
        token = dict(token)
        if "box" in token:
            dets[int(key)] = {"cls": token["cls"]["det"], "xyxy": token.pop("box")}
        bare[key] = token
    (tmp_path / "xml").mkdir()
    (tmp_path / "xml" / "page001.reading.json").write_text(json.dumps({**reading, "tokens": bare}))

    fresh, doubts, changed = two_engines.set_frame(
        _score([(_clef("F", 4), bass)]), _one_page(1), tmp_path / "xml", [])
    assert _pitches(fresh, 0)[0] == "B4" and changed == 1      # no boxes: as before

    (tmp_path / "pages").mkdir()
    (tmp_path / "pages" / "page001.dets_v7_1.json").write_text(json.dumps(dets))
    fresh, doubts, changed = two_engines.set_frame(
        _score([(_clef("F", 4), bass)]), _one_page(1), tmp_path / "xml", [])
    assert _pitches(fresh, 0)[0] == "D3" and changed == 0
    assert [(d.kind, d.resolved) for d in doubts] == [("detections-differ", "")]


def test_a_clef_with_an_octave_figure_is_listed_once_for_its_staff_and_not_changed():
    """A glockenspiel part prints a treble clef with a 15 over it: two octaves
    up.  Copisteria's detector has a class for the 8 and one for the 15 and
    called all five clefs of the page the 8 (0.93 to 0.98), clean and
    photocopied, so all 116 notes are an octave low.  Nothing here can read
    the figure -- no other clef with one is in any keyed set, so a way of
    telling them apart would have been tuned on one page -- and the file is
    left as written; the staff is listed once so that somebody looks."""
    up = "<clef><sign>G</sign><line>2</line><clef-octave-change>1</clef-octave-change></clef>"
    tree = _score([(up, TREBLE), TREBLE, (up, TREBLE)])
    reading = _reading([[_mark("clef_G2_8a")] + Q, Q], [[_mark("clef_G2_8a")] + Q])
    found = frame.as_printed(tree, _one_page(3), {1: reading})
    assert [(d["kind"], d["measure"], d["part"], d["resolved"]) for d in found] == [
        (frame.OCTAVE_CLEF, 0, "P1", "")]
    assert "15" in found[0]["detail"] and found[0]["suggestions"]
    assert _pitches(tree, 0)[0] == "G4"
    plain = _score([(_clef("G", 2), TREBLE)])
    assert frame.as_printed(plain, _one_page(1), {}) == []


# ------------------------------------------------- wired into the two engines

import json  # noqa: E402

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

from sheeets import two_engines as two  # noqa: E402
from tests.test_notes import note  # noqa: E402
from tests.test_transcribe import Canned, page  # noqa: E402


@pytest.fixture
def scan(tmp_path):
    folder = tmp_path / "scan"
    folder.mkdir()
    Image.fromarray(np.full((120, 90), 255, dtype="uint8")).save(folder / "a.png")
    return folder


class _WithReading(Canned):
    """Copisteria leaves `<page>.reading.json` beside each page it reads."""

    def __init__(self, pages, reading):
        super().__init__(pages)
        self.reading = reading

    def recognize_page(self, image, out_dir):
        path = super().recognize_page(image, out_dir)
        path.with_name(f"{path.stem}.reading.json").write_text(json.dumps(self.reading))
        return path


def _eighths(count):
    return "".join(note("C", duration=2) for _ in range(count))


GAP = "<forward><duration>2</duration></forward>"


def test_the_two_engines_are_compared_under_the_metre_the_page_prints(scan, tmp_path):
    """The frame is set before anything is compared: the second engine read
    the 7/8 and its bars, so the bars closed up agree with it and are not on
    the list as bars the engines differ on; each stays listed as rewritten.
    A bar that was a bar-length doubt only under the wrong metre is one no
    longer, and one that does not close up becomes one."""
    padded = _eighths(4) + GAP + _eighths(3)
    first = _WithReading(
        {"page001": page([padded, _eighths(7), padded, _eighths(4) + GAP + GAP + _eighths(2)])},
        _reading([[_mark("meterSig_7_8")] + SEVEN, SEVEN, SEVEN, [_seen()] * 6]))
    second = Canned({"page001": page([_eighths(7)] * 4, time=(7, 8))})
    result = two.read_with_two_engines(
        scan, tmp_path / "out.musicxml", first=first, second=second,
        readings=["plain"], workdir=tmp_path / "work", preview=False)
    tree = ET.parse(result.musicxml)
    assert _times(tree) == [(0, 7, 8, True)]
    assert _shape(_measure(tree, 0)) == [("note", 2)] * 7
    listed = [(d.kind, d.measure) for d in result.doubts if d.resolved]
    assert listed == [("printed-signature", 0), (frame.KIND, 0), (frame.KIND, 2)]
    assert [d.measure for d in result.doubts if d.kind == two.ENGINES_DIFFER] == [3]
    assert [d.measure for d in result.doubts if d.kind == "bar-length"] == [3]
    assert (result.compared, result.agreed) == (4, 3)


def test_a_frame_that_cannot_be_checked_costs_a_warning_not_the_reading(scan, tmp_path,
                                                                         monkeypatch):
    def broken(*args, **kwargs):
        raise ValueError("no such token")
    monkeypatch.setattr(frame, "as_printed", broken)
    bar = _eighths(8)
    result = two.read_with_two_engines(
        scan, tmp_path / "out.musicxml", first=Canned({"page001": page([bar])}),
        second=Canned({"page001": page([bar])}), readings=["plain"],
        workdir=tmp_path / "work", preview=False)
    assert result.measures == 1
    assert any("what the original prints" in w and "no such token" in w for w in result.warnings)


def test_a_bar_the_two_readings_wrote_under_different_times_is_not_taken():
    """Setting both of Copisteria's readings to the time signature the page
    prints must not let its second reading into bars it was kept out of.  On
    a photocopied marimba piece the first reading wrote 48 bars under an
    unprinted 6/8 and the second 26 of them; the 22 between stood under
    different stated times and were never taken.  With both set to the
    printed 3/4, twelve of them were: bars under an octave line the first
    reading had applied and the small detector and Audiveris had not, 33 notes
    lost (891 right to 858).  `timed_apart` names the bars from the two files
    as written and `take_second_readings` leaves them: offline over the 43
    percussion pieces, the 16 generated cases and 100 piano systems, no piece
    then holds a note fewer than before the frame was set.

    Refusing bars that differ only by octave was tried first and is not here:
    it gave 21 notes on the clean pages of that piece and lost 15 on another
    photocopied one, where the octave line was the first reading's mistake
    (2026-11-12)."""
    three = "".join(note(step) for step in "CDE")
    other_three = "".join(note(step) for step in "CDG")
    first = page([three, three], time=(6, 8))
    second = page([three, other_three], time=(3, 4))
    apart = two.timed_apart(first, second)
    assert sorted(index for _part, index in apart) == [0, 1]
    assert two.timed_apart(second, second) == set()

    framed, checker = page([three, three], time=(3, 4)), page([three, other_three], time=(3, 4))
    assert two.take_second_readings(framed, second, checker, [], apart) == 0
    assert [n.findtext("pitch/step") for n in _measure(framed, 1).findall("note")] == list("CDE")
    assert two.take_second_readings(framed, second, checker, []) == 1


# ------------------------------------------------------------ key signatures


def _k(fifths, number=None):
    return (f'<key{"" if number is None else f" number={chr(34)}{number}{chr(34)}"}>'
            f"<fifths>{fifths}</fifths></key>")


def _keys(tree, part=0):
    return [(index, int(k.findtext("fifths")))
            for index, measure in enumerate(tree.getroot().findall("part")[part].findall("measure"))
            for k in measure.findall("attributes/key")]


def _line(first, measures, printed, second, plain=True, page=1):
    return frame.Line(page=page, first=first, measures=measures, printed=tuple(printed),
                      second=second, plain=plain)


PLAIN_BAR = _p("F", 4) + _p("C", 5) + _p("G", 4) + _p("B", 4)


def test_a_key_signature_every_staff_prints_and_the_second_engine_read_is_set_and_the_notes_follow():
    """Copisteria's writer settles a line's key itself, and on real piano
    systems it wrote no sharps or flats under a signature its own detector saw
    on both staves at 0.99: every F, C and G of the line then a semitone out.
    On the fresh hundred (2026-11-13) five systems, 38 staff-bars, the
    signatures 3 sharps, 5 sharps, 4 flats, 4 sharps and 4 flats; Audiveris
    had read the same signature on all five.  Set, and each note with no
    accidental of its own given the signature's: 126 to 270 of 337 notes
    right in the finished files; of the 32 staff-bars whose notes changed 28
    better, 4 the same (one staff under a wrong clef as well), none worse."""
    tree = _score([(_k(0), PLAIN_BAR), PLAIN_BAR])
    found = frame.keys_as_printed(tree, [_line(0, 2, [3], 3)])
    assert _keys(tree) == [(0, 3)]
    assert _pitches(tree, 0) == ["F#4", "C#5", "G#4", "B4"]
    assert _pitches(tree, 1) == ["F#4", "C#5", "G#4", "B4"]
    assert [(d["kind"], d["part"], d["measure"], d["number"], d["page"], bool(d["resolved"]))
            for d in found] == [(frame.KIND, "P1", 0, "1", 1, True)]
    assert "no sharps or flats" in found[0]["detail"] and "3 sharps" in found[0]["detail"]
    assert "6 note" in found[0]["detail"]
    assert found[0]["suggestions"] == ["key signature no sharps or flats, as the reading had it"]


def test_a_printed_accidental_and_the_same_line_after_it_in_the_bar_are_not_respelled():
    """The signature is a reading; a natural printed before a note is one too,
    and holds for its line to the barline.  Another octave of the same name
    takes the signature, and so does the next bar."""
    bar = (_p("B", 4, accidental="natural") + _p("B", 4) + _p("B", 3)
           + _p("E", 5, alter=1, accidental="sharp") + _p("E", 5, alter=1))
    tree = _score([(_k(0), bar), _p("B", 4) * 4])
    frame.keys_as_printed(tree, [_line(0, 2, [-2], -2)])
    assert _pitches(tree, 0) == ["B4", "B4", "Bb3", "E#5", "E#5"]
    assert _pitches(tree, 1) == ["Bb4"] * 4


def test_a_file_in_one_wrong_key_is_respelled_from_that_key():
    """Three sharps written, four flats printed: the file's F sharp is an F
    with nothing before it, and is F natural under four flats; its B natural
    is B flat."""
    bar = _p("F", 4, alter=1) + _p("B", 4) + _p("C", 5, alter=1) + _p("D", 5)
    tree = _score([(_k(3), bar)])
    frame.keys_as_printed(tree, [_line(0, 1, [-4], -4)])
    assert _keys(tree) == [(0, -4)]
    assert _pitches(tree, 0) == ["F4", "Bb4", "C5", "Db5"]


def test_nothing_is_set_unless_every_staff_prints_it_and_the_second_engine_read_it():
    """The guard, on the fresh hundred: on seven lines every staff printed
    one signature and the file was in another.  The five whose signature was
    the key's were set and the other two were not: one where the detector saw
    5 sharps on both staves and the key is 4 flats until a change in that
    line (it also saw a second signature there, faintly, and the file changes
    key in the line), and one where Audiveris had no key on one staff.  79
    lines printed one signature on every staff and Audiveris had it on 59."""
    def tried(line):
        tree = _score([(_k(0), PLAIN_BAR), PLAIN_BAR], [(_k(0), PLAIN_BAR), PLAIN_BAR])
        before = ET.tostring(tree.getroot())
        assert frame.keys_as_printed(tree, [line]) == []
        return ET.tostring(tree.getroot()) == before

    assert tried(_line(0, 2, [3, 3], 2))           # the second engine read another
    assert tried(_line(0, 2, [3, 3], None))        # or not one key on all its staves
    assert tried(_line(0, 2, [3, 4], 3))           # the staves print different signatures
    assert tried(_line(0, 2, [3, None], 3))        # one staff's was not seen
    assert tried(_line(0, 2, [3], 3))              # fewer staves seen than the file has
    assert tried(_line(0, 2, [3, 3], 3, plain=False))   # another signature seen on the line
    assert tried(_line(0, 2, [0, 0], 0))           # the file's own key


def test_a_line_on_which_the_file_changes_key_is_left_alone():
    tree = _score([(_k(0), PLAIN_BAR), (_k(5), PLAIN_BAR)])
    assert frame.keys_as_printed(tree, [_line(0, 2, [3], 3)]) == []
    assert _keys(tree) == [(0, 0), (1, 5)]


def test_the_files_key_is_written_back_on_the_line_after_if_that_line_is_not_set():
    """Only the line whose signature was seen and read is set.  The file's
    own key goes on from the next line, as it did, and is now stated there."""
    tree = _score([(_k(0), PLAIN_BAR), PLAIN_BAR, PLAIN_BAR])
    frame.keys_as_printed(tree, [_line(0, 2, [3], 3), _line(2, 1, [3], None)])
    assert _keys(tree) == [(0, 3), (2, 0)]
    assert _pitches(tree, 2) == ["F4", "C5", "G4", "B4"]


def test_two_lines_set_to_the_same_signature_state_it_once():
    tree = _score([(_k(0), PLAIN_BAR), PLAIN_BAR, PLAIN_BAR])
    found = frame.keys_as_printed(tree, [_line(0, 2, [3], 3), _line(2, 1, [3], 3)])
    assert _keys(tree) == [(0, 3)]
    assert _pitches(tree, 2) == ["F#4", "C#5", "G#4", "B4"]
    assert [d["measure"] for d in found] == [0, 2]


def test_staves_written_under_different_keys_are_each_respelled_from_their_own():
    """One of the five: the upper staff written with no signature and the
    lower with two flats, as two parts, where both print four flats.  The
    lower staff's B flat stays B flat and its A becomes A flat."""
    upper = _p("B", 4) + _p("A", 4) + _p("D", 5) + _p("C", 5)
    lower = _p("B", 2, alter=-1) + _p("A", 2) + _p("E", 3, alter=-1) + _p("D", 3)
    tree = _score([(_k(0), upper)], [(_k(-2), lower)])
    found = frame.keys_as_printed(tree, [_line(0, 1, [-4, -4], -4)])
    assert _keys(tree, 0) == [(0, -4)] and _keys(tree, 1) == [(0, -4)]
    assert _pitches(tree, 0, part=0) == ["Bb4", "Ab4", "Db5", "C5"]
    assert _pitches(tree, 0, part=1) == ["Bb2", "Ab2", "Eb3", "Db3"]
    assert [d["part"] for d in found] == ["P1", "P2"]
    assert "2 flats" in found[1]["detail"]


def test_two_staves_of_one_part_under_keys_of_their_own_are_set_together():
    both = _p("B", 4, staff=1) * 2 + _backup(4) + _p("B", 2, alter=-1, staff=2) + _p("A", 2, staff=2)
    tree = _score([(_k(0, 1) + _k(-2, 2), both)], staves=2)
    found = frame.keys_as_printed(tree, [_line(0, 1, [-4, -4], -4)])
    assert _keys(tree) == [(0, -4)]
    assert tree.getroot().find("part/measure/attributes/key").get("number") is None
    assert _pitches(tree, 0) == ["Bb4", "Bb4", "Bb2", "Ab2"]
    assert len(found) == 1 and found[0]["staff"] is None


def test_a_signature_alone_in_a_bar_is_the_bars_where_it_stands_at_its_head():
    """The thick rest behind a 2/4 was not seen, and the time was "not known"
    from there on; a signature close before the bar's end warns of the next
    line and says nothing of its own bar (2027-01-02)."""
    line = _boxed(_mark("barLine_single"), (900, 1000, 904, 1080))
    for x, taken in ((420, True), (860, False)):
        tree = _score([(_time(4, 4), EIGHT), _bar_rest(8), EIGHT], time=None)
        reading = _reading([[_mark("meterSig_4_4")] + [_seen()] * 8,
                            [_boxed(_mark("meterSig_2_4"), (x, 1000, x + 30, 1080)), line],
                            [_mark("meterSig_4_4")] + [_seen()] * 8])
        frame.as_printed(tree, _one_page(3), {1: reading})
        assert ((1, 2, 4, True) in _times(tree)) is taken


def test_a_rest_the_writer_hid_to_fill_its_own_metre_comes_out_with_the_gap():
    """A page prints 5/8 4/8 3/8 bar by bar; the writer took the 4/8 for a 3/8, laid the last
    note over the rest before it and put a hidden rest of no value behind (2027-01-02)."""
    hidden = f'<note print-object="no"><rest/><duration>1</duration></note>'
    tree = _score([(_time(3, 8), _note() * 3), (_time(3, 8, shown=False), _note() * 3 + _backup(1) + _note() + hidden)],
                  time=None)
    found = frame.as_printed(tree, _one_page(2), {1: _reading(
        [[_mark("meterSig_3_8")] + [_seen()] * 3, [_mark("meterSig_4_8")] + [_seen()] * 4])})
    assert _times(tree) == [(0, 3, 8, True), (1, 4, 8, True)]          # printed, so it shows
    assert _shape(_measure(tree, 1)) == [("note", 1)] * 4
    assert all(d["resolved"] for d in found)
