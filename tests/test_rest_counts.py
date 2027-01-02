"""A multi-bar rest's count, read off the page and written into the file.

No tesseract here: the number over a rest is handed in, and what is tested
is which bars are looked at, what is written and what is said.  The readings
are tokens in Copisteria's order, as in `test_rhythm.py`.
"""
from xml.etree import ElementTree as ET

from sheeets import rest_counts, witness
from sheeets.transcribe import PageRead


def _measure_token(x0, x1, first):
    return {"cls": {"v": "measure", "det": "measure"}, "clef": {"v": "G2" if first else None},
            "box": [x0, 100, x1, 140]}


def _sign(x, line=True):
    cls = "multiRest" if line else "mRest_measure"
    return {"real": {"det": 1.0, "p": 1.0}, "cls": {"v": cls, "det": cls},
            "box": [x - 40, 115, x + 40, 125]}


def _head(x):
    return {"real": {"det": 1.0, "p": 1.0}, "cls": {"v": "note_quarter", "det": "note_quarter"},
            "pos": {"v": 0}, "voice": {"v": 1}, "box": [x - 6, 115, x + 6, 125]}


def _reading(bars):
    tokens, i = {}, 0
    for b, bar in enumerate(bars):
        tokens[str(i)] = _measure_token(200 * b, 200 * b + 200, b == 0)
        i += 1
        for token in bar:
            tokens[str(i)] = token
            i += 1
    return {"tokens": tokens, "staves": 1, "systems": 1}


NOTE = ("<note><pitch><step>C</step><octave>5</octave></pitch><duration>4</duration>"
        "<voice>1</voice><type>whole</type></note>")
REST = '<note><rest measure="yes"/><duration>4</duration><voice>1</voice></note>'


def _score(*measures, counts=None):
    inner = []
    for i, m in enumerate(measures):
        head = "<attributes><divisions>1</divisions><time><beats>4</beats><beat-type>4" \
               "</beat-type></time></attributes>" if i == 0 else ""
        if counts and i in counts:
            head += (f"<attributes><measure-style><multiple-rest>{counts[i]}</multiple-rest>"
                     "</measure-style></attributes>")
        inner.append(f'<measure number="{i + 1}">{head}{m}</measure>')
    return ET.ElementTree(ET.fromstring(
        '<score-partwise version="4.0"><part-list><score-part id="P1"><part-name>P1'
        '</part-name></score-part></part-list><part id="P1">' + "".join(inner)
        + "</part></score-partwise>"))


def _page(count):
    return [PageRead(page=1, first_measure=0, measures=count, parts=1)]


def _reads(answers):
    """A reader that gives the count for the sign whose middle is at x."""
    def read(_gray, box, _top, _space, **_):
        return answers.get(int((box[0] + box[2]) / 2))
    return read


def _run(tree, bars, answers):
    held = len(tree.getroot().find("part").findall("measure"))
    return rest_counts.as_printed(tree, _page(held), {1: _reading(bars)}, {1: object()},
                                  _reads(answers))


def test_a_rest_under_a_number_is_made_that_many_bars():
    """A side-drum part with no bar numbers (2026-11-30): the page prints one
    bar with 14 over a thick line, the file had one bar of rest, and every
    bar after it was numbered 13 too low with nothing said."""
    tree = _score(NOTE, REST, NOTE)
    doubts, put = _run(tree, [[_head(100)], [_sign(300)], [_head(500)]], {300: 14})
    measures = tree.getroot().find("part").findall("measure")
    assert len(measures) == 16 and put == [(1, 13)]
    assert measures[1].findtext("attributes/measure-style/multiple-rest") == "14"
    assert all(m.find("note/rest") is not None for m in measures[1:15])
    assert measures[15].find("note/pitch") is not None
    assert [m.get("number") for m in measures] == [str(n) for n in range(1, 17)]
    assert len(doubts) == 1 and doubts[0]["resolved"] == rest_counts.RESOLVED
    assert doubts[0]["measure"] == 1 and "14" in doubts[0]["detail"]


def test_two_rests_on_a_line_each_keep_their_own_place():
    tree = _score(REST, NOTE, REST)
    doubts, put = _run(tree, [[_sign(100)], [_head(300)], [_sign(500)]], {100: 3, 500: 2})
    measures = tree.getroot().find("part").findall("measure")
    assert len(measures) == 6 and put == [(0, 2), (2, 1)]
    assert measures[3].find("note/pitch") is not None
    assert [d["measure"] for d in doubts] == [0, 4]
    assert measures[4].findtext("attributes/measure-style/multiple-rest") == "2"


def test_a_thick_line_whose_number_is_not_read_is_said_and_left_one_bar():
    tree = _score(NOTE, REST)
    doubts, put = _run(tree, [[_head(100)], [_sign(300)]], {})
    assert put == [] and len(tree.getroot().find("part").findall("measure")) == 2
    assert [d["kind"] for d in doubts] == [rest_counts.UNREAD] and not doubts[0]["resolved"]
    assert "numbered too low" in doubts[0]["detail"]


def test_a_whole_bar_rest_with_no_number_is_one_bar_and_nothing_is_said():
    tree = _score(NOTE, REST)
    doubts, put = _run(tree, [[_head(100)], [_sign(300, line=False)]], {})
    assert put == [] and doubts == []


def test_a_one_over_a_bar_of_rest_adds_nothing():
    """The same part prints 1 over every single bar of rest."""
    tree = _score(NOTE, REST)
    doubts, put = _run(tree, [[_head(100)], [_sign(300, line=False)]], {300: 1})
    assert put == [] and doubts == []


def test_a_bar_with_notes_in_the_file_is_never_made_a_rest():
    """The sign is the first engine's own; where its file has notes in that
    bar the two do not agree about the bar and nothing is written."""
    tree = _score(NOTE, NOTE)
    doubts, put = _run(tree, [[_head(100)], [_sign(300)]], {300: 8})
    assert put == [] and doubts == []
    assert len(tree.getroot().find("part").findall("measure")) == 2


def test_a_rest_the_file_already_counts_is_left_and_a_different_number_is_said():
    """A count set from the page's bar numbers (`reconcile`) is the stronger
    reading: it is arithmetic over the whole line, this is one digit read."""
    tree = _score(NOTE, REST, REST, REST, NOTE, counts={1: 3})
    reading = [[_head(100)], [_sign(300)], [_head(500)]]
    doubts, put = _run(tree, reading, {300: 8})
    assert put == [] and len(tree.getroot().find("part").findall("measure")) == 5
    assert [d["kind"] for d in doubts] == [rest_counts.DIFFERS]
    assert doubts[0]["suggestions"] == ["a rest of 8 bars"]
    again, put = _run(_score(NOTE, REST, REST, REST, NOTE, counts={1: 3}), reading, {300: 3})
    assert again == [] and put == []


def test_a_bar_the_other_part_plays_in_is_left_alone():
    """The page prints one staff and the file has two parts: a rest of many
    bars is a rest of every part, and the other plays here."""
    tree = _two_parts([NOTE, REST], [NOTE, NOTE])
    doubts, put = _run(tree, [[_head(100)], [_sign(300)]], {300: 4})
    assert put == [] and doubts == []


def _picture():
    """A staff 40 px tall at y 100 (lines 10 apart) with a thick bar on its
    middle line from x 250 to 350."""
    import numpy as np

    gray = np.full((240, 600), 255, dtype=np.uint8)
    for k in range(5):
        gray[100 + 10 * k:101 + 10 * k, :] = 0
    gray[117:124, 250:350] = 0
    return gray


def test_a_thick_line_the_first_engine_has_no_sign_for_is_said():
    """A march part's rest of 17 bars (2026-11-30): a long thin bar the
    detector did not box at all, so the file had nothing to hang a count on
    and said nothing.  The picture is looked at the way the bar numbers'
    reader looks for these."""
    reading = _reading([[_head(100)], [], [_head(500)]])
    (seen,) = rest_counts.thick_lines(reading, _picture())
    assert seen["line"] == 1 and 250 <= seen["x"] <= 350
    tree = _score(NOTE, REST, NOTE)
    doubts, put = rest_counts.as_printed(tree, _page(3), {1: reading}, {1: _picture()})
    assert put == [] and [d["kind"] for d in doubts] == [rest_counts.UNREAD]
    assert doubts[0]["measure"] is None and "line 1 of this page" in doubts[0]["detail"]


def test_a_thick_line_the_first_engine_boxed_is_not_said_twice():
    reading = _reading([[_head(100)], [_sign(300)], [_head(500)]])
    assert rest_counts.thick_lines(reading, _picture()) == []


def test_a_beam_along_a_staff_of_one_line_is_no_rest():
    """Two lines of bongos were said to hold rests nobody could read (2027-01-01)."""
    reading = _reading([[_head(100)], [_head(280), _head(320)], [_head(500)]])
    assert rest_counts.thick_lines(reading, _picture()) == []


def test_an_old_block_sign_read_in_pieces_is_one_rest_under_its_number():
    """LilyPond and older publishers print a rest of up to ten bars as
    blocks between the lines; the first engine boxes the pieces as whole-bar
    and half rests.  Of 64 multi-bar rests on the 45 engraved pieces, 59 are
    such blocks or on a piano staff."""
    half = {"real": {"det": 1.0, "p": 1.0}, "cls": {"v": "rest_half", "det": "rest_half"},
            "box": [330, 115, 350, 122]}
    tree = _score(NOTE, REST, NOTE)
    doubts, put = _run(tree, [[_head(100)], [_sign(290, line=False), half], [_head(500)]],
                       {300: 3})
    assert put == [(1, 2)] and len(tree.getroot().find("part").findall("measure")) == 5
    assert doubts[0]["resolved"] == rest_counts.RESOLVED


def test_a_bar_with_a_shorter_rest_or_a_note_on_the_page_is_not_looked_at():
    quarter = {"real": {"det": 1.0, "p": 1.0},
               "cls": {"v": "rest_quarter", "det": "rest_quarter"}, "box": [330, 110, 340, 130]}
    for extra in (quarter, _head(340)):
        tree = _score(NOTE, REST, NOTE)
        doubts, put = _run(tree, [[_head(100)], [_sign(300), extra], [_head(500)]], {300: 3})
        assert put == [] and doubts == []


def test_a_bar_number_over_a_bar_of_plain_rest_is_not_a_count():
    """The owner's first proofread part: a line opens on a bar of rest with
    the bar number 189 over it, and another bar of rest stands under 31.
    Both were written as rests of that many bars -- 218 bars that are not on
    the page.  A sign that is not a thick line stands for ten bars at most."""
    for number in (189, 31, 11):
        tree = _score(NOTE, REST, NOTE)
        doubts, put = _run(tree, [[_head(100)], [_sign(300, line=False)], [_head(500)]],
                           {300: number})
        assert put == [] and doubts == []
    tree = _score(NOTE, REST, NOTE)
    _doubts, put = _run(tree, [[_head(100)], [_sign(300)], [_head(500)]], {300: 31})
    assert put == [(1, 30)]         # under a thick line it is a count


def test_a_small_number_over_the_plain_rest_that_opens_a_later_line_is_not_a_count():
    """Bar numbers 2 to 10 fit an old block sign's count; they are printed
    over the first bar of a line, and never over the first line."""
    def clef():
        return {"real": {"det": 1.0, "p": 1.0}, "cls": {"v": "clef_perc", "det": "clef_perc"},
                "box": [205, 100, 225, 140]}
    tree = _score(NOTE, REST, NOTE)
    doubts, put = _run(tree, [[_head(100)], [clef(), _sign(300, line=False)], [_head(500)]],
                       {300: 5})
    assert put == [] and doubts == []
    tree = _score(REST, NOTE)                    # the piece's first bar: a count
    _doubts, put = _run(tree, [[clef(), _sign(100, line=False)], [_head(300)]], {100: 3})
    assert put == [(0, 2)]


def _stretch(x0, x1, y=120.0, space=10.0):
    from types import SimpleNamespace

    return SimpleNamespace(x0=x0, x1=x1, space=space, y_at=lambda x: y)


def test_the_count_over_a_rest_on_one_line_is_read_off_the_page_as_printed_and_lower():
    """On a one-line staff the count stands close over the bar: its foot two
    spaces above the line, where the staff drawn round the line for the
    reading has its top line.  Looked for above that top line on the drawn
    picture, a 2 and a 3 on the proofread part were half a digit each and
    not read; on the page as printed, from a space above the line, both are."""
    tree = _score(NOTE, REST, REST)
    seen = []

    def read(gray, box, top, space, **_):
        seen.append((gray, int((box[0] + box[2]) / 2), top, space))
        return 3 if gray == "printed" else None

    bars = [[_head(100)], [_sign(300)], [_sign(500)]]
    doubts, put = rest_counts.as_printed(
        tree, _page(3), {1: _reading(bars)}, {1: "drawn"}, read,
        one_line={1: ([_stretch(200, 400)], "printed")})
    assert seen == [("printed", 300, 110.0, 10.0), ("drawn", 500, 100.0, 10.0)]
    assert put == [(1, 2)]
    assert tree.getroot().find("part").findall("measure")[1].findtext(
        "attributes/measure-style/multiple-rest") == "3"


def test_a_rest_on_one_line_boxed_in_two_pieces_is_read_over_one_of_them():
    """The last line of the proofread part: the thick bar came back as two
    overlapping boxes, neither the whole of it, and the count stands over
    the middle of one."""
    tree = _score(NOTE, REST)
    pieces = [_sign(260), _sign(340)]
    pieces[0]["real"] = {"det": 0.6, "p": 0.6}
    doubts, put = rest_counts.as_printed(
        tree, _page(2), {1: _reading([[_head(100)], pieces])}, {1: "drawn"}, _reads({340: 2}),
        one_line={1: ([_stretch(200, 400)], "printed")})
    assert put == [(1, 1)]


def test_on_a_drawn_page_a_count_the_drawn_bars_deny_is_not_taken():
    """The owner's second percussion part: a rest of 2 bars and one of 3, with
    a change of time between, run into one bar by the first engine, were read
    off the picture as one rest of 60.  The 55 bars too many kept the drawn
    bars, whose digits are exact, from being lined up at all.  Not reading a
    drawn page's picture at all lost 11 counts of 27 on engraved percussion,
    where no printed bar number proves the drawing's own, and taking only a
    count drawn somewhere on the page lost 2 more: a bar with no number read
    in the drawing says nothing."""
    def run(bars, page=1):
        tree = _score(NOTE, REST, NOTE)
        held = len(tree.getroot().find("part").findall("measure"))
        return rest_counts.as_printed(tree, _page(held),
                                      {1: _reading([[_head(100)], [_sign(300)], [_head(500)]])},
                                      {1: object()}, _reads({300: 60}),
                                      drawn={page: [(500.0, 10.0, [(0, 200, 1)]), (120.0, 10.0, bars)]})
    assert run([(200, 280, 2), (280, 400, 3)]) == ([], [])     # two printed bars under the sign
    assert run([(200, 400, 4)]) == ([], [])                    # another number drawn over it
    assert run([(200, 400, 60)])[1] == [(1, 59)]
    assert run([(200, 400, 1)])[1] == [(1, 59)]                # no number read in the drawing
    assert run([(200, 400, None)])[1] == [(1, 59)]             # one not known
    assert run([(200, 280, 2), (280, 400, 3)], page=2)[1] == [(1, 59)]


REPEAT_START = ('<attributes><measure-style><measure-repeat type="start">1</measure-repeat>'
                "</measure-style></attributes>")
REPEAT_STOP = '<attributes><measure-style><measure-repeat type="stop"/></measure-style></attributes>'


def test_a_rest_straight_after_a_run_of_repeat_signs_gets_its_count_and_still_ends_the_run():
    """A `<measure-repeat type="stop">` closes the run before it; the bar
    holding it is a rest, not a repeat.  Three printed rests of 3 after runs
    of one-bar repeat signs went without their count, and writing the count
    took the stop away with the old styles (bk-008, scan round s2)."""
    tree = _score(NOTE, REPEAT_START + NOTE, REPEAT_STOP + REST, NOTE)
    doubts, put = _run(tree, [[_head(100)], [_head(300)], [_sign(500)], [_head(700)]], {500: 3})
    measures = tree.getroot().find("part").findall("measure")
    assert put == [(2, 2)] and len(measures) == 6
    styles = measures[2].findall("attributes/measure-style")
    assert [r.get("type") for s in styles for r in s.findall("measure-repeat")] == ["stop"]
    assert measures[2].findtext("attributes/measure-style/multiple-rest") == "3"
    assert all(m.find("attributes") is None for m in measures[3:5])


def test_a_bar_that_stands_for_a_repeated_bar_is_not_a_rest_to_count():
    tree = _score(NOTE, REPEAT_START + REST, NOTE)
    doubts, put = _run(tree, [[_head(100)], [_sign(300)], [_head(500)]], {300: 3})
    assert put == [] and doubts == []


# Two parts, one staff each, one system: the upper staff at 100-140, the lower at 300-340.
def _two_staff_reading(upper, lower):
    tokens, i = {}, 0
    for y, bars in ((100, upper), (300, lower)):
        for b, bar in enumerate(bars):
            measure = _measure_token(200 * b, 200 * b + 200, b == 0)
            measure["box"] = [200 * b, y, 200 * b + 200, y + 40]
            tokens[str(i)] = measure
            i += 1
            for token in bar:
                token = {**token, "box": [token["box"][0], y + 15, token["box"][2], y + 25]}
                tokens[str(i)] = token
                i += 1
    return {"tokens": tokens, "staves": 2, "systems": 1}


def _two_parts(upper, lower):
    def part(pid, measures):
        inner = []
        for i, m in enumerate(measures):
            head = "<attributes><divisions>1</divisions><time><beats>4</beats><beat-type>4" \
                   "</beat-type></time></attributes>" if i == 0 else ""
            inner.append(f'<measure number="{i + 1}">{head}{m}</measure>')
        return f'<part id="{pid}">' + "".join(inner) + "</part>"
    return ET.ElementTree(ET.fromstring(
        '<score-partwise version="4.0"><part-list>'
        '<score-part id="P1"><part-name>P1</part-name></score-part>'
        '<score-part id="P2"><part-name>P2</part-name></score-part></part-list>'
        + part("P1", upper) + part("P2", lower) + "</score-partwise>"))


def _two_reads(answers):
    """A reader that gives the count for the sign at (x of its middle, staff's top)."""
    def read(_gray, box, top, _space, **_):
        return answers.get((int((box[0] + box[2]) / 2), int(round(top))))
    return read


def _run_two(tree, upper, lower, answers):
    span = [PageRead(page=1, first_measure=0, measures=len(upper), parts=2)]
    return rest_counts.as_printed(tree, span, {1: _two_staff_reading(upper, lower)},
                                  {1: object()}, _two_reads(answers))


def test_a_count_between_two_resting_staves_makes_every_part_that_many_bars():
    """One player's two staves, both resting, one count printed between them
    (2026-12-11, read as two parts): nothing was written, the file is one
    part per staff and only a part of one staff was looked at."""
    tree = _two_parts([NOTE, REST, NOTE], [NOTE, REST, NOTE])
    upper = [[_head(100)], [_sign(300)], [_head(500)]]
    lower = [[_head(100)], [_sign(300)], [_head(500)]]
    doubts, put = _run_two(tree, upper, lower, {(300, 100): 10, (300, 300): 10})
    assert put == [(1, 9)]
    for part in tree.getroot().findall("part"):
        measures = part.findall("measure")
        assert len(measures) == 12
        assert measures[1].findtext("attributes/measure-style/multiple-rest") == "10"
        assert [m.get("number") for m in measures] == [str(n) for n in range(1, 13)]
    assert [d["kind"] for d in doubts] == [rest_counts.KIND] and doubts[0]["part"] is None


def test_a_rest_in_one_part_only_is_not_made_many_bars():
    """A part's rest of many bars is every part's: where the other plays,
    the bar cannot be many bars and nothing is written or said here."""
    tree = _two_parts([NOTE, REST, NOTE], [NOTE, NOTE, NOTE])
    upper = [[_head(100)], [_sign(300)], [_head(500)]]
    lower = [[_head(100)], [_head(300)], [_head(500)]]
    doubts, put = _run_two(tree, upper, lower, {(300, 100): 10})
    assert put == [] and doubts == []
    assert all(len(p.findall("measure")) == 3 for p in tree.getroot().findall("part"))


def test_parts_whose_counts_differ_are_left_one_bar_and_said():
    tree = _two_parts([NOTE, REST, NOTE], [NOTE, REST, NOTE])
    upper = [[_head(100)], [_sign(300)], [_head(500)]]
    lower = [[_head(100)], [_sign(300)], [_head(500)]]
    doubts, put = _run_two(tree, upper, lower, {(300, 100): 10, (300, 300): 6})
    assert put == []
    assert all(len(p.findall("measure")) == 3 for p in tree.getroot().findall("part"))
    assert [d["kind"] for d in doubts] == [rest_counts.DIFFERS]
    assert "10, 6" in doubts[0]["detail"] and doubts[0]["suggestions"] == [
        "a rest of 6 bars", "a rest of 10 bars"]


def test_a_count_read_over_one_part_only_is_said_not_written():
    tree = _two_parts([NOTE, REST, NOTE], [NOTE, REST, NOTE])
    upper = [[_head(100)], [_sign(300)], [_head(500)]]
    lower = [[_head(100)], [_sign(300)], [_head(500)]]
    doubts, put = _run_two(tree, upper, lower, {(300, 100): 10})
    assert put == []
    assert [d["kind"] for d in doubts] == [rest_counts.UNREAD]
    assert "10, nothing" in doubts[0]["detail"]


def test_two_staves_that_say_the_same_speak_for_one_that_shows_nothing():
    """A score of three percussion staves prints each count three times; one
    block not made out cost five of its first ten rests (2027-01-01)."""
    from sheeets.rest_cells import Cell

    def cell(count, signs=None, number=None):
        return [Cell(count, (0.0, 0.0, 1.0, 1.0), thick=False, signs=signs, number=number)]

    bars = [ET.fromstring("<measure><note><rest/></note></measure>")]
    two, sure = cell(2, 2), cell(2, 2, 2)
    agreed = rest_counts._agreed_on
    assert agreed([two, None, two], bars) == [two, two, two]
    assert agreed([sure, None], bars) == [sure, sure]
    assert agreed([two, cell(1), two], bars) == [two, two, two]
    for cells in ([two, None], [two, cell(3, 3), two], [None, None]):
        assert agreed(cells, bars) == cells
    played = [ET.fromstring("<measure><note><pitch/></note></measure>")]
    assert agreed([two, None, two], played) == [two, None, two]


def test_the_count_under_the_staff_is_looked_for_too(monkeypatch):
    """count_over reads both sides; the nearer number stands."""
    from sheeets import barnum
    import numpy as np

    def clusters(_gray, x0, x1, edge, space, threshold, under=False):
        return [(95, 172, 12, 20)] if under else []          # 12 under the bottom line at 160
    monkeypatch.setattr(barnum, "_clusters_between", clusters)
    monkeypatch.setattr(barnum, "count_digits", lambda *a, **k: "5")
    gray = np.full((300, 300), 255, np.uint8)
    assert rest_counts.count_over(gray, (60, 135, 140, 145), 120.0, 10.0) == 5
    assert rest_counts.count_over(gray, (60, 135, 140, 145), 120.0, 10.0, under=False) is None
    # a number as near the next staff's top line as this one's bottom: kept;
    # clearly nearer it: not this staff's
    assert rest_counts.count_over(gray, (60, 135, 140, 145), 120.0, 10.0,
                                  others=[(204.0, 244.0)]) == 5        # 12 and 12
    assert rest_counts.count_over(gray, (60, 135, 140, 145), 120.0, 10.0,
                                  others=[(196.0, 236.0)]) is None     # 12 and 4


def test_a_number_under_a_barline_is_the_bars_number_not_a_count(monkeypatch):
    """A book of the owner's backup numbers every bar under its barline,
    and puts a bar's one whole rest near the bar's start: 7, 9, 10 and 12
    were read as counts under four such bars (25 bars that are not there).
    A number on the staff's barline is the bar's; one clear of it stands."""
    from sheeets import barnum
    import numpy as np

    def clusters(_gray, x0, x1, edge, space, threshold, under=False):
        return [(95, 172, 12, 20)] if under else []
    monkeypatch.setattr(barnum, "_clusters_between", clusters)
    monkeypatch.setattr(barnum, "count_digits", lambda *a, **k: "7")
    gray = np.full((300, 300), 255, np.uint8)
    assert rest_counts.count_over(gray, (60, 135, 140, 145), 120.0, 10.0,
                                  barlines=[98.0]) is None
    assert rest_counts.count_over(gray, (60, 135, 140, 145), 120.0, 10.0,
                                  barlines=[55.0, 150.0]) == 7


def test_a_number_nearer_one_of_two_resting_staves_is_both_staves_count():
    """The number stands between the staves, a little nearer the upper: the
    lower staff is first denied it as the upper's, then reads it with the
    upper's number allowed, and the two rest the same bars."""
    tree = _two_parts([NOTE, REST, NOTE], [NOTE, REST, NOTE])
    upper = [[_head(100)], [_sign(300)], [_head(500)]]
    lower = [[_head(100)], [_sign(300)], [_head(500)]]
    asked = []

    def read(_gray, box, top, _space, others=(), **_):
        asked.append((int(round(top)), [int(t) for t, _b in others]))
        if int(round(top)) == 100:
            return 10
        return None if any(abs(t - 100) < 1 for t, _b in others) else 10

    span = [PageRead(page=1, first_measure=0, measures=3, parts=2)]
    doubts, put = rest_counts.as_printed(tree, span, {1: _two_staff_reading(upper, lower)},
                                         {1: object()}, read)
    assert put == [(1, 9)] and [d["kind"] for d in doubts] == [rest_counts.KIND]
    assert (300, []) in asked and (300, [100]) in asked


def test_a_page_of_one_staff_keeps_its_counts_when_a_later_page_has_two_players():
    """A player who opens on one staff and divides on the last page
    (2027-01-01): with two parts in the file, the pages of one staff were
    asked for two and every counted rest on them was lost."""
    tree = _two_parts([NOTE, REST, NOTE], [REST, REST, REST])
    reading = _reading([[_head(100)], [_sign(300)], [_head(500)]])
    doubts, put = rest_counts.as_printed(
        tree, [PageRead(page=1, first_measure=0, measures=3, parts=1)], {1: reading}, {1: object()},
        _two_reads({(300, 100): 10}))
    assert put == [(1, 9)]
    assert [len(p.findall("measure")) for p in tree.getroot().findall("part")] == [12, 12]


def test_a_rest_the_file_holds_beside_empty_bars_is_one_rest_of_the_printed_count():
    """One rest of 8 stood as two empty bars and a rest of 6."""
    gap = "<forward><duration>4</duration></forward>"
    tree = _score(NOTE, gap, gap, REST, REST, NOTE, counts={3: 2})
    measures = tree.getroot().find("part").findall("measure")
    assert rest_counts._with_empties(measures, 3, 2, 5) is None       # one bar short of it
    assert rest_counts._with_empties(measures, 3, 2, 4) == 1
    assert [m.findtext("attributes/measure-style/multiple-rest") for m in measures] == [
        None, "4", None, None, None, None]
    assert all(m.find("note/rest") is not None and m.find("forward") is None for m in measures[1:5])
    part = tree.getroot().find("part")      # the reading has the two empty bars still
    assert witness.printed_bars(part, 0, 6) == [0, 1, 5]
    assert witness.read_bars(part, 0, 6) == [0, 1, 1, 1, 5]


def test_a_repeat_sign_called_a_rest_is_not_given_the_number_over_it():
    """A copyist's "5" over the fifth bar of a run of repeat signs was five
    bars of rest (2027-01-02)."""
    from test_repeat_ink import BOTTOM, TOP, _page as page_of, _sign as sign_on, _token as token

    gray = page_of()
    sign_on(gray, 550)
    measure = token("measure", [400, TOP, 700, BOTTOM])
    rest = token("multiRest", [520, TOP + 15, 580, BOTTOM - 15])
    reading = {"tokens": {"0": measure, "1": rest}, "staves": 1}
    assert rest_counts.no_slash([rest], reading, gray) == []
    gray = page_of()
    gray[(TOP + BOTTOM) // 2 - 6:(TOP + BOTTOM) // 2 + 7, 470:630] = 0
    assert rest_counts.no_slash([rest], reading, gray) == [rest]
