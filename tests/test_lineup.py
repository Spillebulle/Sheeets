"""A page's reading lined up with the file's bars where the whole page is not.

No engine here: the MusicXML and the `.reading.json` are built in each test,
shaped the way Copisteria writes them.  The measurements are in `NOTES.md`,
"Lining up the part of a page that is certain (2026-11-13)".
"""

from xml.etree import ElementTree as ET

from sheeets import frame, lineup, repeat_signs, witness
from sheeets.transcribe import PageRead

_STEPS = "CDEFGAB"


def _n(place=0, value="quarter", staff=None, rest=False):
    """A note of the file, `place` steps above middle C."""
    pitch = "<rest/>" if rest else (f"<pitch><step>{_STEPS[place % 7]}</step>"
                                    f"<octave>{4 + place // 7}</octave></pitch>")
    return (f"<note>{pitch}<duration>1</duration><voice>1</voice><type>{value}</type>"
            + (f"<staff>{staff}</staff>" if staff else "") + "</note>")


def _score(*parts, staves=1):
    body = []
    for n, measures in enumerate(parts, start=1):
        inner = []
        for i, m in enumerate(measures):
            head = ("<attributes><divisions>1</divisions>"
                    + (f"<staves>{staves}</staves>" if staves > 1 else "")
                    + "</attributes>") if i == 0 else ""
            inner.append(f'<measure number="{i + 1}">{head}{m}</measure>')
        body.append(f'<part id="P{n}">{"".join(inner)}</part>')
    return ET.ElementTree(ET.fromstring(
        '<score-partwise version="4.0"><part-list>'
        + "".join(f'<score-part id="P{n}"><part-name>P{n}</part-name></score-part>'
                  for n in range(1, len(parts) + 1))
        + "</part-list>" + "".join(body) + "</score-partwise>"))


def _head(place=0, value="quarter"):
    return {"real": {"det": 1.0, "p": 1.0},
            "cls": {"v": f"note_{value}", "p": 1.0, "det": f"note_{value}"},
            "dots": {"v": 0, "p": 1.0}, "pos": {"v": place, "p": 1.0}, "onset_p": 1.0}


def _mark(cls):
    return {"real": {"det": 1.0, "p": 1.0}, "cls": {"v": cls, "p": 1.0, "det": cls}}


def _reading(*lines, staves, systems, heads=None):
    """Each line a list of bars, each bar a list of tokens, in Copisteria's
    order (system, staff, bar).  `heads`: for each line, the bars whose
    measure token carries a clef -- the first only, unless said."""
    tokens, i = {}, 0
    for n, bars in enumerate(lines):
        marked = heads[n] if heads else (0,)
        for b, bar in enumerate(bars):
            tokens[str(i)] = {"cls": {"v": "measure", "p": 1.0},
                              "clef": {"v": "G2" if b in marked else None}}
            i += 1
            for token in bar:
                tokens[str(i)] = token
                i += 1
    return {"tokens": tokens, "staves": staves, "systems": systems}


def _page(count, parts=1):
    return PageRead(page=1, first_measure=0, measures=count, parts=parts)


def _places(found):
    """(staff, measure) -> the places of the heads lined up with it."""
    return {where: [t["pos"]["v"] for t in tokens if "pos" in t]
            for where, tokens in sorted(found.items())}


def _lined(tree, reading, count, parts=1):
    staves = witness._staves(tree)
    span = _page(count, parts)
    printed = witness.printed_bars(staves[0][0], 0, count)
    return witness.tokens_by_bar(reading, len(staves), printed,
                                 witness.staves_on(staves, span))


# ------------------------------------------------------------ one staff


def test_one_staff_with_a_clef_head_not_read_is_lined_up_bar_after_bar():
    """The crooked scan of the fleet: fourteen lines, thirteen clef heads read,
    95 bars read and 95 written.  Two lines run together in the reading; which
    bar is which does not change.  87 of its 87 bars with notes hold the
    file's notes."""
    tree = _score([_n(0), _n(1), _n(2), _n(3)])
    reading = _reading([[_head(0)], [_head(1)], [_head(2)], [_head(3)]], staves=2, systems=2)
    assert _places(_lined(tree, reading, 4)) == {(0, 0): [0], (0, 1): [1], (0, 2): [2],
                                                 (0, 3): [3]}


def test_a_repeat_sign_written_out_in_notes_is_no_bar_that_differs():
    """A part of rests and one-bar repeat signs: the file holds the bar before
    again where the page prints a sign, and five such bars of eleven had the
    whole page, 14 rests of many bars on it, left without its counts."""
    tree = _score([_n(0), _n(0), _n(0), _n(3)])
    sign = _mark("mRpt_simile")
    reading = _reading([[_head(0)], [sign]], [[sign], [_head(3)]], staves=3, systems=3)
    assert _places(_lined(tree, reading, 4)) == {(0, 0): [0], (0, 1): [], (0, 2): [], (0, 3): [3]}
    # with no sign read there, two bars of four that differ are a line-up that does not hold
    bare = _reading([[_head(0)], []], [[], [_head(3)]], staves=3, systems=3)
    assert _lined(tree, bare, 4) is None


def test_one_staff_with_a_bar_more_read_than_written_is_not_lined_up():
    tree = _score([_n(0), _n(1), _n(2)])
    reading = _reading([[_head(0)], [_head(1)], [_head(2)], [_head(3)]], staves=2, systems=2)
    assert _lined(tree, reading, 3) is None


def test_a_bar_read_with_nothing_in_it_is_stepped_over_where_the_file_has_that_many_fewer():
    """Copisteria writes two boxes of a staff under one bar column as one bar,
    so an empty box leaves no bar in its file.  The owner's second part, page
    2 (2026-12-09): 67 bars read, 62 written, 5 of the 67 empty; the other 62
    hold the file's notes in 15 of the 15 bars that have any, and the page,
    which lined up with nothing before, gives its eight rests their counts."""
    tree = _score([_n(0), _n(1), _n(2), _n(3)])
    reading = _reading([[_head(0)], [_head(1)], []], [[_head(2)], [_head(3)]],
                       staves=2, systems=2)
    assert _places(_lined(tree, reading, 4)) == {(0, 0): [0], (0, 1): [1], (0, 2): [2],
                                                 (0, 3): [3]}


def test_empty_bars_are_not_stepped_over_where_the_counts_still_differ():
    """One other page of the 303 the finding side and the owner's parts read
    had empty bars in its reading, and its file wrote them: 48 read, 48
    written.  Only exactly the surplus is stepped over."""
    tree = _score([_n(0), _n(1), _n(2)])
    reading = _reading([[_head(0)], [], [_head(1)], []], [[_head(2)], [_head(3)]],
                       staves=2, systems=2)
    assert _lined(tree, reading, 3) is None


def test_nothing_is_lined_up_on_the_counts_alone():
    """As many bars read as written, and not one of them the file's: the
    reading is of something else, and the counts agreeing is an accident."""
    tree = _score([_n(0) * 2, _n(1) * 3, _n(2) * 2, _n(3) * 3])
    reading = _reading([[_head(0)], [_head(1)], [_head(2)], [_head(3)]], staves=2, systems=2)
    assert _lined(tree, reading, 4) is None


def test_bars_with_no_notes_say_nothing_and_nothing_is_lined_up_on_them():
    tree = _score([_n(rest=True), _n(rest=True)])
    reading = _reading([[_mark("rest_whole")], [_mark("rest_whole")]], staves=3, systems=3)
    assert _lined(tree, reading, 2) is None


# ------------------------------------------------- clefs in the wrong places


def _piano(*bars):
    """One part of two staves; each bar (upper place, lower place)."""
    return _score([_n(up, staff=1) + _n(down, "half", staff=2) for up, down in bars], staves=2)


def test_a_clef_changed_in_mid_line_does_not_start_a_line():
    """Four real piano systems of the hundred: the reader marks the bar a clef
    changes in the way it marks a line's first, and three staves' worth of
    marks stood on a system of two."""
    tree = _piano((0, 7), (1, 8), (2, 9))
    reading = _reading([[_head(0)], [_head(1)], [_head(2)]],
                       [[_head(7, "half")], [_head(8, "half")], [_head(9, "half")]],
                       staves=2, systems=1, heads=[(0,), (0, 2)])
    assert _places(_lined(tree, reading, 3)) == {
        (0, 0): [0], (0, 1): [1], (0, 2): [2], (1, 0): [7], (1, 1): [8], (1, 2): [9]}


def test_a_clef_head_not_read_on_the_lower_staff_still_ends_the_upper_one():
    tree = _piano((0, 7), (1, 8))
    reading = _reading([[_head(0)], [_head(1)]], [[_head(7, "half")], [_head(8, "half")]],
                       staves=2, systems=1, heads=[(0,), ()])
    assert _places(_lined(tree, reading, 2)) == {(0, 0): [0], (0, 1): [1],
                                                 (1, 0): [7], (1, 1): [8]}


def test_staves_that_hold_different_numbers_of_bars_are_not_lined_up():
    """Eight bars read for four written on two staves is not four and four
    unless the marks say so: here they make five and three, and dealt out
    evenly the lower staff's line would start a bar early.  (Dealing a single
    system out evenly whatever the marks was not built.  The one benchmark
    page it would add, a marimba's last, has a sliver of a bar before each
    clef and both marks a bar late; that is one page, engraved.)"""
    tree = _piano((0, 7), (1, 8), (2, 9), (3, 10))
    reading = _reading([[_head(0)], [_head(1)], [_head(2)], [_head(3)], [_head(4)]],
                       [[_head(7, "half")], [_head(8, "half")], [_head(9, "half")]],
                       staves=2, systems=1, heads=[(0, 1), (0,)])
    assert _lined(tree, reading, 4) is None


# ------------------------------------------- a system with fewer staves


def test_a_fragment_of_the_line_below_is_left_out_and_the_system_lined_up():
    """Seven real piano systems: the picture catches the top of the next line,
    Copisteria reads it as a system of one staff and writes it as bars of its
    own.  The system is lined up; the fragment's bars are not in the answer."""
    tree = _piano((0, 7), (1, 8), (5, 0))
    tree.getroot().find("part").findall("measure")[2].remove(
        tree.getroot().find("part").findall("measure")[2].findall("note")[1])
    reading = _reading([[_head(0)], [_head(1)]], [[_head(7, "half")], [_head(8, "half")]],
                       [[_head(5)]], staves=3, systems=2)
    assert _places(_lined(tree, reading, 3)) == {(0, 0): [0], (0, 1): [1],
                                                 (1, 0): [7], (1, 1): [8]}


def test_a_fragment_above_or_below_is_told_apart_by_the_notes():
    """Three lines of two bars on a file of two staves and four bars: the
    fragment is the first line or the last, and the counts allow both.  The
    line-up whose heads are the file's notes is the one."""
    tree = _score([_n(5, "eighth", staff=2), _n(6, "eighth", staff=2),
                   _n(0, staff=1) + _n(7, "half", staff=2),
                   _n(1, staff=1) + _n(8, "half", staff=2)], staves=2)
    reading = _reading([[_head(5, "eighth")], [_head(6, "eighth")]], [[_head(0)], [_head(1)]],
                       [[_head(7, "half")], [_head(8, "half")]], staves=3, systems=2)
    assert _places(_lined(tree, reading, 4)) == {(0, 2): [0], (0, 3): [1],
                                                 (1, 2): [7], (1, 3): [8]}


def test_two_line_ups_that_both_fit_the_notes_are_neither_taken():
    """The same music on all three lines: nothing says which two are the
    system."""
    tree = _score([_n(0, staff=1) + _n(0, staff=2)] * 4, staves=2)
    reading = _reading([[_head(0)], [_head(0)]], [[_head(0)], [_head(0)]],
                       [[_head(0)], [_head(0)]], staves=3, systems=2)
    assert _lined(tree, reading, 4) is None


def test_a_page_with_fewer_parts_than_the_file_is_lined_up_with_the_parts_it_has():
    """Pages are joined from the top (`transcribe.join_pages`): a page read as
    one part in a file of two holds the first part's bars.  Three pages of the
    seven-page fleet part."""
    tree = _score([_n(0), _n(1)], [_n(rest=True), _n(rest=True)])
    reading = _reading([[_head(0)]], [[_head(1)]], staves=2, systems=2)
    assert _places(_lined(tree, reading, 2, parts=1)) == {(0, 0): [0], (0, 1): [1]}
    assert _lined(tree, reading, 2, parts=2) is None


# --------------------------------------------------------- what is unchanged


def test_a_page_that_lines_up_whole_is_lined_up_as_it_always_was():
    """No check of the notes there: 643 cached readings of a page line up
    whole, and every bar of every one is where it was (0 differ)."""
    tree = _piano((0, 7), (1, 8))
    reading = _reading([[_head(3)], [_head(4)]], [[_head(3)], [_head(4)]], staves=2, systems=1)
    staves = witness._staves(tree)
    assert _places(_lined(tree, reading, 2)) == _places(
        witness.tokens_by_bar(reading, 2, [0, 1])) == {
        (0, 0): [3], (0, 1): [4], (1, 0): [3], (1, 1): [4]}
    assert len(staves) == 2


def test_without_the_files_staves_a_page_that_does_not_line_up_is_refused():
    reading = _reading([[_head(0)], [_head(1)], [_head(2)], [_head(3)]], staves=2, systems=2)
    assert witness.tokens_by_bar(reading, 1, [0, 1, 2, 3]) is None


# ------------------------------------------------------------- the callers


def test_the_witness_checks_the_system_beside_a_fragment():
    tree = _piano((0, 7), (1, 8), (2, 9), (5, 0))
    tree.getroot().find("part").findall("measure")[3].remove(
        tree.getroot().find("part").findall("measure")[3].findall("note")[1])
    reading = _reading([[_head(0)], [_head(1)], [_head(2), _head(4, "eighth")]],
                       [[_head(7, "half")], [_head(8, "half")], [_head(9, "half")]],
                       [[_head(5)]], staves=3, systems=2)
    found = witness.reading_doubts(tree, [_page(4)], {1: reading})
    assert [(d["staff"], d["measure"]) for d in found] == [(1, 2)]


def test_a_repeat_sign_is_found_in_a_system_beside_a_fragment():
    tree = _piano((0, 7), (1, 8), (5, 0))
    tree.getroot().find("part").findall("measure")[2].remove(
        tree.getroot().find("part").findall("measure")[2].findall("note")[1])
    reading = _reading([[_head(0)], [_head(1), _mark("mRpt_1")]],
                       [[_head(7, "half")], [_head(8, "half")]],
                       [[_head(5)]], staves=3, systems=2)
    assert list(repeat_signs.seen(tree, [_page(3)], {1: reading})) == [(0, 1)]


def _timed(beats, kind, notes):
    return (f"<attributes><time><beats>{beats}</beats><beat-type>{kind}</beat-type></time>"
            f"</attributes>{notes}")


def test_past_bars_that_were_not_lined_up_the_printed_metre_is_not_known():
    """The system prints 3/4 and the file has 4/4, and the file is set.  The
    fragment after it was not lined up, so whatever it prints was not seen:
    on the next page the metre is the file's again, not the 3/4 carried over
    bars nobody read."""
    three = _n(0) * 3
    tree = _score([_timed(4, 4, three), three, _n(5), three], [_n(7) * 3, _n(8) * 3, "", _n(7) * 3])
    spans = [PageRead(page=1, first_measure=0, measures=3, parts=2),
             PageRead(page=2, first_measure=3, measures=1, parts=2)]
    first = _reading([[_mark("meterSig_3_4")] + [_head(0)] * 3, [_head(0)] * 3],
                     [[_mark("meterSig_3_4")] + [_head(7)] * 3, [_head(8)] * 3],
                     [[_head(5)]], staves=3, systems=2)
    second = _reading([[_head(0)] * 3], [[_head(7)] * 3], staves=2, systems=1)
    frame.as_printed(tree, spans, {1: first, 2: second})
    times = [(i, m.findtext("attributes/time/beats"))
             for i, m in enumerate(tree.getroot().find("part").findall("measure"))
             if m.find("attributes/time") is not None]
    assert times == [(0, "3"), (2, "4")]


def test_past_bars_that_were_not_lined_up_the_printed_clef_is_not_known():
    """A bass clef seen at the head of the system moves its notes; the
    fragment's bars were not lined up, and the bar after them is left under
    the clef the file has."""
    clef = '<attributes><clef><sign>G</sign><line>2</line></clef></attributes>'
    tree = _score([clef + _n(0), _n(1), _n(5), _n(2)], [_n(7), _n(8), "", _n(9)])
    spans = [PageRead(page=1, first_measure=0, measures=3, parts=2),
             PageRead(page=2, first_measure=3, measures=1, parts=2)]
    first = _reading([[_mark("clef_F4"), _head(0)], [_head(1)]], [[_head(7)], [_head(8)]],
                     [[_head(5)]], staves=3, systems=2)
    second = _reading([[_head(2)]], [[_head(9)]], staves=2, systems=1)
    found = frame.clefs_as_printed(tree, spans, {1: first, 2: second})
    assert sorted(d["measure"] for d in found) == [0, 1]


def test_candidates_are_every_line_up_the_counts_allow():
    reading = _reading([[_head(5)], [_head(6)]], [[_head(0)], [_head(1)]],
                       [[_head(7)], [_head(8)]], staves=3, systems=2)
    found = lineup.candidates(reading, 2, 4)
    assert sorted(sorted(c.values()) for c in found) == [
        [(0, 0), (0, 1), (1, 0), (1, 1)], [(0, 2), (0, 3), (1, 2), (1, 3)]]
