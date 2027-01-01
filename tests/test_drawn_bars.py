"""The file's bars held against the bars a drawn page draws (`drawn_bars`).

Each test draws a page (`drawn_page`), says what the first engine read of it
and writes the file that engine would have written.  No PDF and no score.
What each case was on real paper, with its figures, is in `NOTES.md`, "The
last bars".
"""

import copy
from xml.etree import ElementTree as ET

import numpy as np
import pytest
from drawn_page import DOWN, LEFT, SPACE, TOP, WIDE, Page

from sheeets import drawn_bars, dropped_bars, two_engines, vector, witness
from sheeets.transcribe import Doubt, PageRead, TranscribeResult

QUARTERS = {"16th": 0.25, "eighth": 0.5, "quarter": 1, "half": 2, "whole": 4}
DIVISIONS = 4


def note(value="quarter", head=None, grace=False):
    return ("<note>" + ("<grace/>" if grace else "")
            + "<unpitched><display-step>C</display-step><display-octave>5</display-octave>"
              "</unpitched>"
            + ("" if grace else f"<duration>{int(QUARTERS[value] * DIVISIONS)}</duration>")
            + f"<voice>1</voice><type>{value}</type>"
            + (f"<notehead>{head}</notehead>" if head else "") + "</note>")


def rest(quarters=4):
    return (f'<note><rest measure="yes"/><duration>{int(quarters * DIVISIONS)}</duration>'
            "<voice>1</voice></note>")


FOUR = note() * 4
CLOSED = '<barline location="right"><bar-style>light-light</bar-style></barline>'


def score(*lines, metre=(4, 4), divisions=DIVISIONS):
    """A file of one unpitched staff: a list of bars for each line."""
    body, number = "", 1
    for row, bars in enumerate(lines):
        for k, bar in enumerate(bars):
            head = '<print new-system="yes"/>' if row and not k else ""
            if number == 1:
                head = (f"<attributes><divisions>{divisions}</divisions><time>"
                        f"<beats>{metre[0]}</beats><beat-type>{metre[1]}</beat-type></time>"
                        "<clef><sign>percussion</sign></clef></attributes>")
            body += f'<measure number="{number}">{head}{bar}</measure>'
            number += 1
    return ET.ElementTree(ET.fromstring(
        '<score-partwise><part-list><score-part id="P1"/></part-list>'
        f'<part id="P1">{body}</part></score-partwise>'))


def write(page, tree, picture=None):
    bars = len(tree.getroot().find("part").findall("measure"))
    return drawn_bars.as_printed(tree, [PageRead(page=1, first_measure=0, measures=bars, parts=1)],
                                 {1: page.reading()}, {1: page.layer}, {1: page.boxes},
                                 {} if picture is None else {1: picture})


def measures(tree):
    return tree.getroot().find("part").findall("measure")


def values(measure):
    return [("~" if n.find("grace") is not None else "") + n.findtext("type")
            for n in measure.findall("note") if n.find("rest") is None]


def said(written, resolved):
    return [d for d in written.doubts if d["resolved"] == resolved]


def test_a_file_that_holds_what_the_page_draws_is_left_alone():
    page = Page()
    page.line(0, [4, "rest", 4], first=(4, 4))
    page.line(1, [4, 4], number=4)
    page.line(2, [4], number=6)
    tree = score([FOUR, rest(), FOUR], [FOUR, FOUR], [FOUR])
    before = ET.tostring(tree.getroot())
    written = write(page, tree)
    assert ET.tostring(tree.getroot()) == before
    assert not written.doubts and not written.put_in
    assert written.whole == written.timed == {1} and written.silent == {1}


def test_a_rest_the_file_holds_as_one_bar_is_given_the_count_drawn_over_it():
    page = Page()
    page.line(0, [4, ("thick", 3), 4], first=(4, 4))
    page.line(1, [4], number=6)
    page.line(2, [4], number=7)
    tree = score([FOUR, rest() + CLOSED, FOUR], [FOUR], [FOUR])
    written = write(page, tree)
    now = measures(tree)
    assert [m.get("number") for m in now] == ["1", "2", "3", "4", "5", "6", "7"]
    assert now[1].findtext("attributes/measure-style/multiple-rest") == "3"
    assert written.put_in == [(2, 2, 1)] and len(said(written, drawn_bars.COUNTED)) == 1
    # The double barline drawn after the rest stands after its last bar.
    assert now[1].find("barline") is None and now[3].find("barline") is not None


def _breaks(tree):
    return [k for k, m in enumerate(measures(tree)) if m.find("print[@new-system='yes']") is not None]


def test_a_page_the_file_holds_as_one_line_is_broken_where_the_drawn_lines_begin():
    """Copisteria writes no line breaks where its barlines do not count its
    measures, and such a page was given to the drawing not at all: on the
    finding side's drawn pieces six pages of four works (2026-12-09), and the
    owner's second part's page 2, whose eight rests of several bars stayed
    one bar each, about 30 bars short and every number after 68 wrong.  Each
    bar goes to the line its own heads and rests stand on in the reading."""
    page = Page()
    page.line(0, [4, ("thick", 3), 4], first=(4, 4))
    page.line(1, [4, 4], number=6)
    page.line(2, [4], number=8)
    tree = score([FOUR, rest(), FOUR, FOUR, FOUR, FOUR])
    written = write(page, tree)
    now = measures(tree)
    assert [m.get("number") for m in now] == [str(k) for k in range(1, 9)]
    assert now[1].findtext("attributes/measure-style/multiple-rest") == "3"
    assert _breaks(tree) == [5, 7]
    assert len(said(written, drawn_bars.BROKEN)) == 1 and written.whole == {1}


def test_a_bar_nothing_was_seen_in_between_two_lines_goes_where_both_lines_can_be_given():
    """A bar with no head or rest read in it has no line of its own; between
    two lines it is dealt out only where exactly one way lets both lines be
    given their bars."""
    page = Page()
    page.line(0, [4, ["?quarter"]], first=(4, 4))
    page.line(1, [4], number=3)
    page.line(2, [4], number=4)
    tree = score([FOUR, FOUR, FOUR, FOUR])
    write(page, tree)
    assert _breaks(tree) == [2, 3]


def test_a_break_after_a_line_does_not_fall_among_the_bars_of_its_last_rest():
    """A rest of several bars an earlier step wrote as that many measures ends
    a line: the break goes after all of them.  On a finding piece the first
    version broke after the rest's first measure, a line of one bar
    (2026-12-09)."""
    page = Page()
    page.line(0, [4, ("thick", 3)], first=(4, 4))
    page.line(1, [4, 4], number=5)
    page.line(2, [4], number=7)
    tree = score([FOUR, *_rest_of(3), FOUR, FOUR, FOUR])
    written = write(page, tree)
    assert _breaks(tree) == [4, 6] and not written.put_in


def test_a_page_count_of_missing_bars_is_settled_where_each_is_said_at_its_place():
    """Every line of the page given its bars, and the one bar with notes that
    no reading holds named where it stands: the page-wide count of missing
    bars says nothing more.  On a finding piece (2026-12-09) the drawing named
    three bars of two lines and the page's doubts stayed open beside them, so
    the bars missing were said twice."""
    page = Page()
    page.line(0, [4, 4, 4], first=(4, 4), unread=(1,))
    page.line(1, [4], number=4)
    page.line(2, [4], number=5)
    tree = score([FOUR, FOUR], [FOUR], [FOUR])
    written = write(page, tree)
    placed = [d for d in written.doubts if d["kind"] == "missing-bars"]
    assert len(placed) == 1 and placed[0]["number"] == "2" and written.named == {1}
    counts = [Doubt("missing-bars", "about 1 bar of this page may be missing", page=1),
              Doubt("bar-count", "page 1 system 1: 1 bar(s) the original has", page=1)]
    drawn_bars.settle(counts, written)
    assert all(d.resolved for d in counts)


def test_a_page_count_of_missing_bars_stays_where_a_line_was_not_given():
    page = Page()
    page.line(0, [4, 4, 4], first=(4, 4), unread=(1,))
    page.line(1, [4], number=7)              # its number does not add up: the line is not given
    page.line(2, [4], number=8)
    tree = score([FOUR, FOUR], [FOUR], [FOUR])
    written = write(page, tree)
    counts = [Doubt("missing-bars", "about 1 bar of this page may be missing", page=1)]
    drawn_bars.settle(counts, written)
    assert not written.named and not counts[0].resolved


def test_a_file_with_line_breaks_is_not_broken_again():
    page = Page()
    page.line(0, [4, 4], first=(4, 4))
    page.line(1, [4], number=3)
    page.line(2, [4], number=4)
    tree = score([FOUR, FOUR, FOUR], [FOUR])
    written = write(page, tree)
    assert not said(written, drawn_bars.BROKEN)


def _rest_of(count):
    style = f"<attributes><measure-style><multiple-rest>{count}</multiple-rest></measure-style></attributes>"
    return [style + rest()] + [rest()] * (count - 1)


def test_a_rest_longer_in_the_file_than_the_page_draws_it_loses_the_bars_too_many():
    """`reconcile` had read 11 over an empty bar and 12 over the rest before
    it: 25 bars too many in the owner's second part, every number after them
    wrong, on a page whose own drawing proves the count (2026-12-04)."""
    page = Page()
    page.line(0, [4, ("thick", 3), "rest", 4], first=(4, 4))
    page.line(1, [4], number=7)
    page.line(2, [4], number=8)
    tree = score([FOUR, *_rest_of(5)[:-1], rest() + CLOSED, *_rest_of(4), FOUR], [FOUR], [FOUR])
    written = write(page, tree)
    now = measures(tree)
    assert [m.get("number") for m in now] == ["1", "2", "3", "4", "5", "6", "7", "8"]
    assert [m.findtext("attributes/measure-style/multiple-rest") for m in now[:6]] == [
        None, "3", None, None, None, None]
    assert now[3].find("barline") is not None
    assert len(said(written, drawn_bars.COUNTED)) == 2 and written.whole == {1}
    # every bar keeps its doubts, and one on a bar taken out goes to the rest's last
    assert [drawn_bars.shifted(k, written.put_in) for k in range(13)] == [
        0, 1, 2, 3, 3, 3, 4, 4, 4, 4, 5, 6, 7]


def test_a_rest_is_not_shortened_where_a_bar_of_it_holds_something_else():
    page = Page()
    page.line(0, [4, ("thick", 2), 4], first=(4, 4))
    page.line(1, [4], number=5)
    page.line(2, [4], number=6)
    words = "<direction><direction-type><words>solo</words></direction-type></direction>"
    tree = score([FOUR, *_rest_of(3)[:-1], words + rest(), FOUR], [FOUR], [FOUR])
    written = write(page, tree)
    assert len(measures(tree)) == 7 and not written.put_in and written.whole == set()


def test_a_rest_the_file_has_no_bar_for_is_put_in_and_the_line_break_moves_to_it():
    page = Page()
    page.line(0, [4, 4], first=(4, 4))
    page.line(1, [("thick", 3), 4], number=3, unread=(0,))
    page.line(2, [4], number=7)
    tree = score([FOUR, FOUR], [FOUR], [FOUR])
    written = write(page, tree)
    now = measures(tree)
    assert len(now) == 7 and written.put_in == [(2, 3, 1)]
    assert now[2].findtext("attributes/measure-style/multiple-rest") == "3"
    assert now[2].find("print") is not None and now[5].find("print") is None
    assert all(m.get("id", "").startswith(witness.PUT_IN) for m in now[2:5])
    assert len(said(written, drawn_bars.PUT_IN)) == 1


def test_a_line_of_rest_the_first_engine_read_nothing_on_is_put_in_as_a_line_of_its_own():
    """Copisteria dropped the whole staff of a line holding only a rest of 5
    bars, at the head of a page of the owner's third part (and its copy in the
    backup, campaign round 12): every bar after it five low, and the 60
    measures of the page not lined up with the drawing.  The line's count is
    proved by the numbers printed either side, nothing of the file stands on
    it, and the lines either side are given: the rest goes in with its count,
    a line of its own."""
    page = Page()
    page.line(0, [4, 4], first=(4, 4))
    page.line(1, [("thick", 5)], number=3, unread=(0,))
    page.line(2, [4], number=8)
    tree = score([FOUR, FOUR], [FOUR])
    written = write(page, tree)
    now = measures(tree)
    assert [m.get("number") for m in now] == [str(k) for k in range(1, 9)]
    assert written.put_in == [(2, 5, 1)]
    assert now[2].findtext("attributes/measure-style/multiple-rest") == "5"
    assert _breaks(tree) == [2, 7]
    (doubt,) = said(written, drawn_bars.PUT_IN)
    assert "no bar of the reading stands on this line" in doubt["detail"] and written.whole == {1}


def test_a_line_the_first_engine_read_nothing_on_has_its_rests_put_in_and_its_notes_named():
    """Another work dropped a line of a bar of one note between rests of 7 and
    8: the rests are what the page prints and go in, the bar of notes nobody
    read is named in its place and not invented."""
    page = Page()
    page.line(0, [4, 4], first=(4, 4))
    page.line(1, [("thick", 3), 4], number=3, unread=(0, 1))
    page.line(2, [4], number=7)
    tree = score([FOUR, FOUR], [FOUR])
    written = write(page, tree)
    now = measures(tree)
    assert len(now) == 6 and written.put_in == [(2, 3, 1)]
    assert now[2].findtext("attributes/measure-style/multiple-rest") == "3"
    assert _breaks(tree) == [2, 5]
    (missing,) = [d for d in written.doubts if d["kind"] == "missing-bars"]
    assert "bar 6 as the original counts" in missing["detail"] and not missing["resolved"]


def test_a_line_nothing_was_read_on_is_left_where_the_lines_beside_it_are_not_given():
    """Where the bars round it are not certain, neither is where it goes."""
    page = Page()
    page.line(0, [4], first=(4, 4))
    page.line(1, [("thick", 5)], number=2, unread=(0,))
    page.line(2, [4], number=7)
    tree = score([FOUR, rest()], [FOUR])         # a bar the drawing does not hold: line 0 is not given
    written = write(page, tree)
    assert len(measures(tree)) == 3 and not written.put_in


def test_a_rehearsal_mark_over_the_head_of_a_line_goes_to_the_bar_put_in_there():
    """The owner's second part: mark 26 is drawn over the head of a line whose
    first bar, a rest, the file lacked; it was put on the bar after, and
    stayed there when the rest was put in."""
    page = Page()
    page.line(0, [4, 4], first=(4, 4))
    y = page.line(1, [("thick", 3), 4], number=3, unread=(0,))
    page.line(2, [4], number=7)
    top = y - 2 * SPACE - 100       # clear of the bar number
    page.layer.boxes.append(vector.Box(LEFT - 10, top, LEFT + 20, top + 30))
    page.glyph("Text", ord("C"), LEFT - 4, top + 24, 24.0, 12.0)
    marked = '<direction placement="above"><direction-type><rehearsal>C</rehearsal></direction-type></direction>'
    tree = score([FOUR, FOUR], [marked + FOUR], [FOUR])
    write(page, tree)
    now = measures(tree)
    assert [r.text for r in now[2].iter("rehearsal")] == ["C"]
    assert not list(now[5].iter("rehearsal"))


def test_a_bar_with_notes_in_it_that_no_reading_has_is_said_and_not_written():
    """Music nobody read is not invented, not even as an empty bar."""
    page = Page()
    page.line(0, [4, 4, 4], first=(4, 4), unread=(1,))
    page.line(1, [4, 4], number=4)
    page.line(2, [4], number=6)
    tree = score([FOUR, FOUR], [FOUR, FOUR], [FOUR])
    written = write(page, tree)
    assert len(measures(tree)) == 5 and not written.put_in and not written.whole
    (doubt,) = written.doubts
    assert doubt["kind"] == "missing-bars" and not doubt["resolved"]
    assert "bar 2 as the original counts" in doubt["detail"]


def test_nothing_is_done_where_the_printed_numbers_do_not_prove_the_bars():
    page = Page()
    page.line(0, [4, ("thick", 3), 4], first=(4, 4))
    page.line(1, [4], number=9)
    page.line(2, [4], number=12)
    tree = score([FOUR, rest(), FOUR], [FOUR], [FOUR])
    before = ET.tostring(tree.getroot())
    written = write(page, tree)
    assert ET.tostring(tree.getroot()) == before and not written.doubts and not written.whole


def test_a_line_is_proved_by_a_file_that_holds_exactly_its_bars():
    """A part that numbers its bars only in frames over the staff proved no
    line, and its drawing, whole heads of chords the reading lacked, was not
    asked (2027-01-01)."""
    def given(*lines):
        page = Page()
        for k, _bars in enumerate(lines):
            page.line(k, [4, 4], **({"first": (4, 4)} if not k else {}))
        tree = score(*[[FOUR] * bars for bars in lines])
        bars = len(measures(tree))
        layers, boxes = {1: page.layer}, {1: page.boxes}
        return [placed and [(one.index, one.line.first) for one in placed] for _line, placed in drawn_bars.place(
            tree, [PageRead(page=1, first_measure=0, measures=bars, parts=1)], {1: page.reading()},
            drawn_bars.ruled.lines_of(layers, boxes), drawn_bars.ruled.classes_of(layers, boxes))]

    assert given(2, 2) == [[(0, 1), (1, 1)], [(2, 3), (3, 3)]]


def test_a_line_with_a_rest_of_several_bars_and_no_number_is_proved_by_the_file():
    """A part that numbers nothing but its frames had one line of five proved:
    the others held a rest of two bars, and the let-ring curves, accents and
    words on them were not asked of the drawing (2027-01-01)."""
    def given(*file):
        page = Page()
        page.line(0, [4, ("thick", 2), 4], first=(4, 4))
        page.line(1, [4, 4])
        tree = score(list(file), [FOUR, FOUR])
        layers, boxes = {1: page.layer}, {1: page.boxes}
        spans = [PageRead(page=1, first_measure=0, measures=len(measures(tree)), parts=1)]
        line, placed = drawn_bars.place(
            tree, spans, {1: page.reading()}, drawn_bars.ruled.lines_of(layers, boxes),
            drawn_bars.ruled.classes_of(layers, boxes))[0]
        return placed and [(one.index, one.bar.count) for one in placed]

    assert given(FOUR, *_rest_of(2), FOUR) == [(0, 1), (1, 2), (3, 1)]
    # A rest the file holds as one bar is not what the thick line says.
    assert given(FOUR, rest(), FOUR) is None


def test_two_printed_bars_the_file_ran_into_one_are_cut_at_the_barline():
    page = Page()
    y = page.line(0, [4, 3, ["eighth"] * 3, 4], first=(4, 4))
    page.metre(LEFT + WIDE + 20, y, 3, 4)
    page.metre(LEFT + 2 * WIDE + 20, y, 3, 8)
    page.metre(LEFT + 3 * WIDE + 20, y, 4, 4)
    page.line(1, [4], number=5)
    page.line(2, [4], number=6)
    # The first engine read no barline between the second bar and the third.
    heads = [k for k, t in enumerate(page.tokens) if t["cls"]["v"] == "measure"]
    del page.tokens[heads[2] - 1:heads[2] + 1]
    tree = score([FOUR, note() * 3 + note("eighth") * 3, FOUR], [FOUR], [FOUR])
    written = write(page, tree)
    now = measures(tree)
    assert [values(m) for m in now[1:3]] == [["quarter"] * 3, ["eighth"] * 3]
    assert [(m.findtext("attributes/time/beats"), m.findtext("attributes/time/beat-type"))
            for m in now[:4]] == [("4", "4"), ("3", "4"), ("3", "8"), ("4", "4")]
    assert len(said(written, drawn_bars.CUT)) == 1
    assert now[2].get("id").startswith(witness.PUT_IN) and not now[1].get("id")


@pytest.mark.parametrize("sure", [True, False])
def test_two_printed_bars_whose_first_engine_values_do_not_fill_them_are_cut_only_where_the_drawing_is_sure(
        monkeypatch, sure):
    """The owner's second part, bars 598-599: a bar of drags inside three
    triplets and a bar of rests in 6/4, run into one bar of 17/4.  The first
    engine's values filled neither printed bar (its triplets counted as plain
    eighths, a dotted rest read with two dots), so nothing was cut.  Now they
    are cut where the page's own drawing reads both bars whole and each
    fills its metre (`_sure_of`), the notes at the first engine's values with
    no tuplet, to be written as drawn after (`drawn_whole`).  Where it is not
    sure, nothing is cut and the doubt says so."""
    page = Page()
    y = page.line(0, [4, 3, ["eighth"] * 3, 4], first=(4, 4))
    page.metre(LEFT + WIDE + 20, y, 3, 4)
    page.metre(LEFT + 2 * WIDE + 20, y, 2, 8)                 # three eighths: a triplet, drawn
    page.metre(LEFT + 3 * WIDE + 20, y, 4, 4)
    page.line(1, [4], number=5)
    page.line(2, [4], number=6)
    heads = [k for k, t in enumerate(page.tokens) if t["cls"]["v"] == "measure"]
    del page.tokens[heads[2] - 1:heads[2] + 1]
    triplet = note("eighth").replace("</type>", "</type><time-modification><actual-notes>3</actual-notes>"
                                     "<normal-notes>2</normal-notes></time-modification>")
    tree = score([FOUR, note() * 3 + triplet * 3, FOUR], [FOUR], [FOUR])
    monkeypatch.setattr(drawn_bars, "_sure_of", lambda *args: sure)
    written = write(page, tree)
    now = measures(tree)
    if not sure:
        assert len(now) == 5 and not said(written, drawn_bars.CUT)
        assert any("not cut" in d["detail"] for d in written.doubts)
        return
    assert [values(m) for m in now[1:3]] == [["quarter"] * 3, ["eighth"] * 3]
    assert not list(now[2].iter("time-modification"))
    (cut,) = said(written, drawn_bars.CUT)
    assert "written as drawn" in cut["detail"]


def test_a_fermata_the_file_s_rest_carried_goes_to_the_rest_written_anew_under_one():
    """The owner's second part, bar 599: the fermata written on a rest of the
    bar it had been run into went with that rest when the bar was cut, and
    the rests written anew had none.  Now each goes on a rest drawn under a
    fermata, no more of them than the file's rests carried."""
    from sheeets import ruled

    rest_glyph = lambda x: vector.Glyph("M", 1, x, 0.0, 40.0, x + 10)       # noqa: E731
    fermata = vector.Glyph("M", 2, 52.0, -40.0, 40.0, 70.0)
    line = ruled.Line(page=1, y=0.0, space=14.0, x0=0.0, x1=500.0)
    bar = ruled.Bar(0.0, 300.0, glyphs=[rest_glyph(10.0), rest_glyph(55.0), rest_glyph(120.0), fermata,
                                        vector.Glyph("M", 2, 115.0, -40.0, 40.0, 133.0)])
    placed = drawn_bars.Placed(line, bar, 1, 0)
    columns = [drawn_bars.Event([], "quarter", 0, rest=True, glyphs=[g]) for g in bar.glyphs[:3]]
    measure = ET.fromstring("<measure>" + "<note><rest/><duration>4</duration></note>" * 3 + "</measure>")
    left = drawn_bars._rest_fermatas(measure, columns, placed, {("M", 2): "fermata"}, 1)
    assert left == 0
    assert [n.find("notations/fermata") is not None for n in measure.findall("note")] == [False, True, False]


def test_two_printed_rests_the_file_ran_into_one_bar_are_cut_with_their_counts():
    """The owner's second percussion part: a rest of 2 bars, a change to 3/4
    and a rest of 3, which the first engine wrote as one bar of rest.  The
    count read off the picture made it 60 bars; the drawing says 2 and 3."""
    page = Page()
    y = page.line(0, [4, ("thick", 2), ("thick", 3), 4], first=(4, 4))
    page.metre(LEFT + 2 * WIDE + 20, y, 3, 4)
    page.metre(LEFT + 3 * WIDE + 20, y, 4, 4)
    page.line(1, [4], number=8)
    page.line(2, [4], number=9)
    heads = [k for k, t in enumerate(page.tokens) if t["cls"]["v"] == "measure"]
    del page.tokens[heads[2] - 1:heads[2] + 1]
    tree = score([FOUR, rest() + CLOSED, FOUR], [FOUR], [FOUR])
    written = write(page, tree)
    now = measures(tree)
    assert [m.get("number") for m in now] == [str(k) for k in range(1, 10)]
    assert [m.findtext("attributes/measure-style/multiple-rest") for m in now[:7]] == [
        None, "2", None, "3", None, None, None]
    assert now[3].findtext("attributes/time/beats") == "3"
    assert now[6].findtext("attributes/time/beats") == "4"
    assert now[5].find("barline") is not None and now[1].find("barline") is None
    assert len(said(written, drawn_bars.CUT)) == 1


def _run_together(page, at):
    """The first engine read no barline before printed bar `at` of the
    first line: drop that barline and that bar's opening."""
    heads = [k for k, t in enumerate(page.tokens) if t["cls"]["v"] == "measure"]
    del page.tokens[heads[at] - 1:heads[at] + 1]


def hidden_rest(quarters=4):
    return (f'<note print-object="no"><rest/><duration>{int(quarters * DIVISIONS)}</duration>'
            "<voice>1</voice></note>")


def test_a_rest_of_several_bars_the_file_ran_into_the_bar_of_notes_before_it_is_cut_with_its_count():
    """A finding piece in 2/4 (round 11, 2026-12-09): a bar of a quarter and
    a quarter rest, then a rest of 11 bars, which the first engine wrote as
    one bar with a hidden rest of a bar's length after the notes; 12 bars
    short on its page and nothing on the page lined up.  Of the ten places
    on the finding side where it ran a rest-only bar into a bar of notes,
    four had every drawn head read and filling its metre (four works), and
    each is now cut: the rest written with the count drawn over it, the
    notes at their printed values."""
    page = Page()
    page.line(0, [4, 4, ("thick", 11), 4], first=(4, 4))
    page.line(1, [4], number=15)
    page.line(2, [4], number=16)
    _run_together(page, 2)
    tree = score([FOUR, FOUR + hidden_rest() + CLOSED, FOUR], [FOUR], [FOUR])
    written = write(page, tree)
    now = measures(tree)
    assert [m.get("number") for m in now] == [str(k) for k in range(1, 17)]
    assert values(now[1]) == ["quarter"] * 4 and not now[1].findall("note/rest")
    assert now[2].findtext("attributes/measure-style/multiple-rest") == "11"
    assert all(drawn_bars._silent(m) and m.find("note/rest[@measure='yes']") is not None
               for m in now[2:13])
    # The double barline drawn after the rest stands after its last bar.
    assert now[1].find("barline") is None and now[12].find("barline") is not None
    assert all(m.get("id", "").startswith(witness.PUT_IN) for m in now[2:13])
    (cut,) = said(written, drawn_bars.CUT)
    assert "a rest of 11 bars is drawn in its own bar" in cut["detail"]
    assert written.put_in == [(2, 11, 1)]


def test_a_bar_of_rest_the_file_dropped_before_a_bar_of_notes_is_put_back_where_it_is_drawn():
    """The owner's third part, between printed bars 142 and 149: a bar of
    rest under 2/4 and a bar of notes in 4/4 that the first engine read as
    one bar holding only the notes, so every line head after it was one bar
    low (12 heads of 62 on its copy in the backup).  The whole rest, a bar's
    rest in any metre, did not fill 2/4 at a whole note's value, so nothing
    was cut.  It is drawn in a bar of its own between drawn barlines; it is
    written there, and the notes stay as they were read."""
    page = Page()
    y = page.line(0, [4, "rest", 4], first=(4, 4))
    page.metre(LEFT + WIDE + 20, y, 2, 4)
    page.metre(LEFT + 2 * WIDE + 20, y, 4, 4)
    page.line(1, ["rest"], number=4)       # the rest's character, seen often enough to be named
    page.line(2, ["rest"], number=5)
    _run_together(page, 2)
    tree = score([FOUR, FOUR], [rest()], [rest()])
    written = write(page, tree)
    now = measures(tree)
    assert [m.get("number") for m in now] == ["1", "2", "3", "4", "5"]
    # A whole rest is a bar's rest whatever the metre: here two quarters.
    assert now[1].find("note/rest[@measure='yes']") is not None and not values(now[1])
    assert now[1].findtext("note/duration") == str(2 * DIVISIONS)
    assert now[1].findtext("attributes/time/beats") == "2"
    assert values(now[2]) == ["quarter"] * 4 and now[2].findtext("attributes/time/beats") == "4"
    assert not now[1].get("id") and now[2].get("id").startswith(witness.PUT_IN)
    assert "a bar of rest is drawn in its own bar" in said(written, drawn_bars.CUT)[0]["detail"]


def test_a_whole_rest_that_fills_its_metre_at_its_value_is_cut_as_it_was_before():
    """Under 4/4 a whole rest fills the bar at a whole note's value, and
    `_cut` already wrote it as a whole rest; that stays (one finding piece
    had such a cut, byte for byte the same after round 11)."""
    page = Page()
    page.line(0, [4, "rest", 4], first=(4, 4))
    page.line(1, ["rest"], number=4)
    page.line(2, ["rest"], number=5)
    _run_together(page, 2)
    tree = score([FOUR, FOUR], [rest()], [rest()])
    written = write(page, tree)
    now = measures(tree)
    assert len(now) == 5 and now[1].findtext("note/type") == "whole"
    assert now[1].find("note/rest[@measure='yes']") is None
    assert "drawn in its own bar" not in said(written, drawn_bars.CUT)[0]["detail"]


def test_a_rest_run_into_a_bar_whose_heads_the_file_has_not_all_read_is_cut_off_and_the_bar_of_notes_asked():
    """Six of the ten such places on the finding side: a head of the bar of
    notes no reading holds (or the drawing has no name for), so the notes
    could not be given to their bars one for one.  Until 2027 nothing was
    cut and every bar after it was numbered too low, in one piece up to 12 at
    each of six places.  The rest is certain: it is cut off with its count,
    and the bar of notes is a question."""
    page = Page()
    page.line(0, [4, ["quarter", "quarter", "?half"], ("thick", 3), 4], first=(4, 4))
    page.line(1, [4], number=7)
    page.line(2, [4], number=8)
    _run_together(page, 2)
    tree = score([FOUR, note() * 2 + hidden_rest(6) + CLOSED, FOUR], [FOUR], [FOUR])
    written = write(page, tree)
    now = measures(tree)
    assert [m.get("number") for m in now] == [str(k) for k in range(1, 9)]
    assert values(now[1]) == ["quarter"] * 2 and now[1].findtext("forward/duration") == str(2 * DIVISIONS)
    assert now[2].findtext("attributes/measure-style/multiple-rest") == "3" and written.put_in == [(2, 3, 1)]
    assert now[1].find("barline") is None and now[4].find("barline") is not None
    (asked,) = [d for d in written.doubts if d["kind"] == "bar-count" and not d["resolved"]]
    assert asked["measure"] == 1 and "draws 3 head(s) in this bar and the reading had 2" in asked["detail"]
    assert len(said(written, drawn_bars.CUT)) == 1


def test_a_rest_run_into_the_bar_of_notes_after_it_is_cut_off_before_it():
    """A rest of several bars read as one whole rest, and over its last beat
    the one note read of the next bar.  What was asked of the merged bar
    stays with the notes, and what opens the line goes to the rest."""
    page = Page()
    page.line(0, [("thick", 6), ["quarter", "?half", "quarter"], 4], first=(4, 4))
    page.line(1, [4], number=9)
    page.line(2, [4], number=10)
    _run_together(page, 1)
    beat = f"<backup><duration>{DIVISIONS}</duration></backup>"
    tree = score([rest() + beat + note(), FOUR], [FOUR], [FOUR])
    written = write(page, tree)
    now = measures(tree)
    assert [m.get("number") for m in now] == [str(k) for k in range(1, 11)]
    assert now[0].findtext("attributes/measure-style/multiple-rest") == "6"
    assert now[0].findtext("attributes/divisions") == str(DIVISIONS) and now[6].find("attributes") is None
    assert values(now[6]) == ["quarter"] and now[6].findtext("forward/duration") == str(3 * DIVISIONS)
    assert written.put_in == [(0, 6, 1)]
    (asked,) = [d for d in written.doubts if d["kind"] == "bar-count" and not d["resolved"]]
    assert asked["measure"] == 6 and "the bar of the rest before it" in asked["detail"]


def test_a_bar_is_written_at_its_printed_values_under_the_metre_drawn():
    """Every bar of a passage in changing metres was filled up to 4/4 with
    rests and gaps the page does not print."""
    page = Page()
    y = page.line(0, [4, ["eighth"] * 3, 4], first=(4, 4))
    page.metre(LEFT + WIDE + 20, y, 3, 8)
    page.metre(LEFT + 2 * WIDE + 20, y, 4, 4)
    page.line(1, [4], number=4)
    page.line(2, [4], number=5)
    tree = score([FOUR, note("eighth") * 3 + rest(2.5), FOUR], [FOUR], [FOUR])
    written = write(page, tree)
    bar = measures(tree)[1]
    assert values(bar) == ["eighth"] * 3 and len(bar.findall("note")) == 3
    assert bar.findtext("attributes/time/beats") == "3"
    assert len(said(written, drawn_bars.TIMED)) == len(said(written, drawn_bars.VALUED)) == 1


def test_a_rest_at_the_end_of_a_bar_that_is_not_drawn_goes():
    """A bar of 3/4 with a triplet in it was filled up to 4/4."""
    three = ("<note><unpitched/><duration>2</duration><voice>1</voice><type>eighth</type>"
             "<time-modification><actual-notes>2</actual-notes><normal-notes>1</normal-notes>"
             "</time-modification></note>") * 4
    page = Page()
    y = page.line(0, [4, ["quarter"] + ["eighth"] * 4, 4], first=(4, 4))
    page.metre(LEFT + WIDE + 20, y, 3, 4)
    page.metre(LEFT + 2 * WIDE + 20, y, 4, 4)
    page.line(1, [4], number=4)
    page.line(2, [4], number=5)
    tree = score([FOUR, note() + three + rest(1), FOUR], [FOUR], [FOUR])
    write(page, tree)
    assert measures(tree)[1].find(".//rest") is None
    tree = score([FOUR, three + rest(2), FOUR], [FOUR], [FOUR])     # a head drawn it has not
    write(page, tree)
    assert measures(tree)[1].find(".//rest") is not None


def test_a_time_signature_printed_again_is_in_the_file_again():
    page = Page()
    y = page.line(0, [4, 4, 4], first=(4, 4))
    page.metre(LEFT + 2 * WIDE + 20, y, 4, 4)
    page.line(1, [4], number=4)
    page.line(2, [4], number=5)
    tree = score([FOUR, FOUR, FOUR], [FOUR], [FOUR])
    written = write(page, tree)
    assert [m.find("attributes/time") is not None for m in measures(tree)] ==         [True, False, True, False, False]
    assert len(said(written, drawn_bars.TIMED)) == len(written.doubts) == 1


def test_beams_close_up_where_a_note_leaves_them():
    def beamed(kind):
        return note("eighth").replace("</note>", f'<beam number="1">{kind}</beam></note>')

    measure = ET.fromstring("<measure>" + beamed("begin") + beamed("continue") + note("eighth")
                            + beamed("begin") + "</measure>")
    drawn_bars._mend_beams(measure)
    assert [n.findtext("beam") for n in measure.findall("note")] == ["begin", "end", None, None]


def test_a_note_drawn_small_is_a_grace_note():
    page = Page()
    y = page.line(0, [4, ["~eighth", "quarter", "quarter"], 4], first=(4, 4))
    page.metre(LEFT + WIDE + 20, y, 2, 4)
    page.metre(LEFT + 2 * WIDE + 20, y, 4, 4)
    page.line(1, [4], number=4)
    page.line(2, [4], number=5)
    tree = score([FOUR, note("eighth") + note() * 2 + "<forward><duration>6</duration></forward>",
                  FOUR], [FOUR], [FOUR])
    write(page, tree)
    assert values(measures(tree)[1]) == ["~eighth", "quarter", "quarter"]


def test_a_head_nothing_read_is_a_gap_with_a_doubt_that_says_where():
    page = Page()
    y = page.line(0, [4, ["eighth", "?eighth", "eighth"], 4], first=(4, 4))
    page.metre(LEFT + WIDE + 20, y, 3, 8)
    page.metre(LEFT + 2 * WIDE + 20, y, 4, 4)
    page.line(1, [4], number=4)
    page.line(2, [4], number=5)
    tree = score([FOUR, note("eighth") * 2 + rest(3), FOUR], [FOUR], [FOUR])
    written = write(page, tree)
    bar = measures(tree)[1]
    assert values(bar) == ["eighth", "eighth"] and bar.find("forward") is not None
    (doubt,) = [d for d in written.doubts if d["kind"] == drawn_bars.HEAD_UNREAD]
    assert not doubt["resolved"] and "eighth at beat 1.5" in doubt["suggestions"][0]


def test_a_sign_over_four_bars_is_marked_on_four_and_not_written_out():
    page = Page()
    page.line(0, [4, 4, 4, 4], first=(4, 4))
    page.line(1, [4, 4, 4, 4, 0, 0, 0, 0], number=5, unread=(4, 5, 6))
    page.line(2, [4], number=13)
    y, middle = TOP + DOWN, LEFT + 6 * WIDE
    page.over(middle, y, 4)
    sign = {"cls": {"v": "multiRpt_2", "det": "multiRpt"}, "real": {"p": 1.0, "det": 1.0},
            "grace": {"v": "none"}, "box": [middle - 40, y - 20, middle + 40, y + 20]}
    last = max(k for k, t in enumerate(page.tokens) if t["cls"]["v"] == "measure"
               and k < len(page.tokens) - 8)
    page.tokens.insert(last + 1, sign)
    tree = score([FOUR] * 4, [FOUR] * 5, [FOUR])     # one bar, the one before it copied
    written = write(page, tree)
    now = measures(tree)
    assert len(now) == 13
    start = now[8].find("attributes/measure-style/measure-repeat")
    assert start is not None and (start.get("type"), start.text) == ("start", "4")
    assert now[12].find("attributes/measure-style/measure-repeat").get("type") == "stop"
    assert [bool(values(m)) for m in now[8:12]] == [False, False, False, True]
    (doubt,) = [d for d in written.doubts if d["kind"] == drawn_bars.REPEAT]
    assert "as the original prints it" in doubt["resolved"] and "5" in doubt["suggestions"][0]
    # the engines reading one of its bars two ways is no question either
    assert written.repeated == {8, 9, 10, 11}
    from sheeets.transcribe import Doubt
    under, beside = (Doubt(page=1, part="P1", staff=1, measure=k, number=str(k + 1),
                           kind="engines-differ", detail="read two ways") for k in (11, 12))
    drawn_bars.settle([under, beside], written)
    assert under.resolved and not beside.resolved


def _sign_of_two(page, row, k):
    """A sign over two bars on the barline after bar `k` of line `row`, a 2 over it."""
    y, x = TOP + row * DOWN, LEFT + (k + 1) * WIDE
    page.over(x, y, 2)
    sign = {"cls": {"v": "multiRpt_2", "det": "multiRpt"}, "real": {"p": 1.0, "det": 1.0},
            "grace": {"v": "none"}, "box": [x - 40, y - 20, x + 40, y + 20]}
    bars = [i for i, t in enumerate(page.tokens) if t["cls"]["v"] == "measure"]
    page.tokens.insert(bars[-1], sign)


@pytest.mark.parametrize("before, marked", [(4, True), (("thick", 5), False)])
def test_a_sign_over_two_bars_that_opens_a_line_repeats_the_line_before(before, marked):
    """Three of the owner's pieces open seven lines with such a sign
    (2027-01-01).  The reading had one bar where the page has two, and
    because the repeated bars stood on the line above, nothing was put in and
    every bar after was numbered too low.  Where the bars before are not two
    printed bars of their own, here because a rest of several stands there,
    the sign is left."""
    page = Page()
    page.line(0, [4, before], first=(4, 4))
    page.line(1, [0, 0, 4], number=3 if marked else 7, unread=(0,))
    _sign_of_two(page, 1, 0)
    page.line(2, [4], number=6 if marked else 10)
    tree = score([FOUR, FOUR if marked else rest(4)], [FOUR, FOUR], [FOUR])
    written = write(page, tree)
    signed = [m.find("attributes/measure-style/measure-repeat") for m in measures(tree)]
    if not marked:
        assert all(node is None for node in signed)
        return
    assert [m.get("number") for m in measures(tree)] == ["1", "2", "3", "4", "5", "6"]
    assert (signed[2].get("type"), signed[2].text) == ("start", "2") and signed[4].get("type") == "stop"
    assert measures(tree)[2].find("print") is not None and measures(tree)[3].find("print") is None
    (doubt,) = [d for d in written.doubts if d["kind"] == drawn_bars.REPEAT]
    assert doubt["resolved"]


SIGN = 212                          # the character of a one-bar repeat sign, in the tests' music font


def _signed(page, row, k):
    """A one-bar repeat sign drawn in bar `k` of line `row`, boxed by the
    detector as one; the first engine wrote no bar for it."""
    y, x = TOP + row * DOWN, LEFT + WIDE * k + 130
    page.glyph("Music", SIGN, x, y, 56.0, 30.0)
    page.boxes.append(("mRpt", [x, y - 15, x + 30, y + 15]))


def test_a_bar_repeat_sign_the_file_has_no_bar_for_is_put_in_written_out_as_the_bar_before():
    """On the finding side of the owner's backup (round 9's readings) 54
    printed bars of eight works held only a one-bar repeat sign that the
    first engine wrote no bar for: the line came out short, nothing on it
    could be lined up with the drawing, and every bar after it was numbered
    too low.  The page's bar numbers prove the bar is there; the sign says
    what it plays."""
    page = Page()
    page.line(0, [4, 4, 0, 0, 0], first=(4, 4), unread=(2, 3, 4))
    page.line(1, [4], number=6)
    page.line(2, [4], number=7)
    for k in (2, 3, 4):              # a character the detector boxed three times has its name
        _signed(page, 0, k)
    tree = score([FOUR, note("half") * 2], [FOUR], [FOUR])
    written = write(page, tree)
    now = measures(tree)
    assert [m.get("number") for m in now] == ["1", "2", "3", "4", "5", "6", "7"]
    assert values(now[2]) == values(now[3]) == values(now[4]) == ["half", "half"]
    assert all(m.get("id", "").startswith(witness.PUT_IN) for m in now[2:5])
    start = now[2].find("attributes/measure-style/measure-repeat")
    assert (start.get("type"), start.text) == ("start", "1")
    assert all(m.find("attributes/measure-style/measure-repeat") is None for m in now[3:5])
    assert now[5].find("attributes/measure-style/measure-repeat").get("type") == "stop"
    assert written.put_in == [(2, 3, 1)] and len(said(written, drawn_bars.SIGN_PUT_IN)) == 3
    assert 1 in written.whole
    # each names the bar it repeats by its number as the file now stands
    assert [d["detail"].split("written out as the bar before it (")[1][:6]
            for d in said(written, drawn_bars.SIGN_PUT_IN)] == ["bar 2 ", "bar 3 ", "bar 4 "]


@pytest.mark.parametrize("short", [False, True])
def test_a_bar_an_earlier_step_put_in_is_not_put_in_again(short):
    """2027-01-01: a repeat sign found by its ink gets its bar before the
    drawing is asked, and the drawing put it in once more, for a bar put in
    has nothing read in it: a part of 95 bars came to 107.  Where the earlier
    step put in only some of them the line is left: which are there is not
    known."""
    page = Page()
    page.line(0, [4, 0, 0, 0, 4], first=(4, 4), unread=(1, 2, 3))
    page.line(1, [4], number=6)
    page.line(2, [4], number=7)
    for k in (1, 2, 3):
        _signed(page, 0, k)
    tree = score([FOUR, FOUR, FOUR] if short else [FOUR] * 5, [FOUR], [FOUR])
    for k in (1,) if short else (1, 2, 3):
        measures(tree)[k].set("id", f"{witness.PUT_IN}{k}")
    written = write(page, tree)
    assert len(measures(tree)) == (5 if short else 7)
    assert not written.put_in


@pytest.mark.parametrize("put, want", [(3, 5), (1, 3), (0, 5)])
def test_of_a_run_of_signs_any_bar_may_be_the_one_put_in(put, want):
    """Five signs in a row, three of them read: the ink put the other two in
    after those, the drawing missed them before, and a part of 57 bars came to
    66 (2027-01-01).  Too few put in: which are there is not known."""
    page = Page()
    page.line(0, [4, 0, 0, 0, 4], first=(4, 4), unread=(1, 2, 3))
    page.line(1, [4], number=6)
    page.line(2, [4], number=7)
    for k in (1, 2, 3):
        _signed(page, 0, k)
    tree = score([FOUR] * (2 + put), [FOUR], [FOUR])
    for k in range(put):
        measures(tree)[2 + k].set("id", f"{witness.PUT_IN}{k}")
    write(page, tree)
    assert len(measures(tree)) == want + 2


def _picture(*bars):
    """The page's picture: the first line's staff with four slashes in each of `bars`."""
    page = np.full((int(TOP + 4 * DOWN), int(LEFT + 8 * WIDE)), 255, dtype=np.uint8)
    for k in range(-2, 3):
        page[int(TOP + k * SPACE) - 1:int(TOP + k * SPACE) + 1, int(LEFT):] = 0
    for bar in bars:
        for k in range(4):
            x = LEFT + WIDE * bar + WIDE * (k + 1) / 5
            for t in np.linspace(-1, 1, 300):
                cx, cy = x + 0.75 * SPACE * t, TOP - 0.95 * SPACE * t
                page[int(cy) - 2:int(cy) + 3, int(cx) - 3:int(cx) + 4] = 0
    return page


def test_a_bar_of_slashes_the_file_has_no_bar_for_is_put_in_and_the_signs_after_it_repeat_it():
    """The bar of slashes at the head of a line, of which the first engine saw
    nothing: 11 server pieces lacked 23 such bars, and the one-bar signs after
    each repeated the bar before the line (2027-01-01)."""
    page = Page()
    page.line(0, [4, 0, 0, 0], first=(4, 4), unread=(1,))
    page.line(1, [4], number=5)
    page.line(2, [4], number=6)
    for k in (2, 3):
        _signed(page, 0, k)
    page.boxes.append(("mRpt", [0, 0, 1, 1]))
    page.glyph("Music", SIGN, LEFT + 10, TOP + 3 * DOWN, 56.0, 30.0)      # a third, for its name
    page.boxes.append(("mRpt", [LEFT + 10, TOP + 3 * DOWN - 15, LEFT + 40, TOP + 3 * DOWN + 15]))
    tree = score([note("half") * 2, note("half") * 2, note("half") * 2], [FOUR], [FOUR])
    lacking = copy.deepcopy(tree)
    written = write(page, tree, _picture(1))
    now = measures(tree)
    assert [m.get("number") for m in now] == ["1", "2", "3", "4", "5", "6"]
    for bar in now[1:4]:
        assert [n.findtext("notehead") for n in bar.findall("note")] == ["slash"] * 4
        assert values(bar) == ["quarter"] * 4
    assert values(now[0]) == ["half", "half"] and written.renewed == {2, 3}
    assert written.put_in == [(1, 1, 1)] and "4 rhythm slashes" in said(written, drawn_bars.PUT_IN)[0]["detail"]
    differs = Doubt(page=1, part="P1", staff=1, measure=3, number="4", kind="second-reading-differs", detail="")
    drawn_bars.settle([differs], written)
    assert differs.resolved
    for picture in (None, _picture()):          # nothing to see it by, or nothing there: said, as before
        other = copy.deepcopy(lacking)
        left = write(page, other, picture)
        assert len(measures(other)) == 5 and not left.put_in
        assert [d["kind"] for d in left.doubts if not d["resolved"]] == ["missing-bars"]


def test_a_bar_repeat_sign_the_file_holds_as_an_empty_bar_is_written_out_and_its_doubt_answered():
    """The same pages hold signs the first engine gave a bar and nothing in
    it (a `<forward>`, with a `repeat-sign-unread` doubt offering the bar
    before): on one finding piece five of them beside the two it dropped.
    `repeat_signs.fill` writes such a bar out where Audiveris read the sign;
    the drawing's sign is that witness here.  A run the file closed on the
    bar goes on through it."""
    page = Page()
    page.line(0, [4, 4, 0, 0, 0], first=(4, 4))
    page.line(1, [4], number=6)
    page.line(2, [4], number=7)
    for k in (2, 3, 4):
        _signed(page, 0, k)
    empty = "<forward><duration>16</duration></forward>"
    stop = '<attributes><measure-style><measure-repeat type="stop"/></measure-style></attributes>'
    tree = score([FOUR, note("half") * 2, empty, stop + empty, empty], [FOUR], [FOUR])
    written = write(page, tree)
    now = measures(tree)
    assert len(now) == 7 and not written.put_in
    assert values(now[2]) == values(now[3]) == values(now[4]) == ["half", "half"]
    assert now[2].find("attributes/measure-style/measure-repeat").get("type") == "start"
    assert now[3].find("attributes/measure-style") is None
    assert now[5].find("attributes/measure-style/measure-repeat").get("type") == "stop"
    assert written.signed == {2, 3, 4} and len(said(written, drawn_bars.SIGN_WRITTEN)) == 3
    unread = Doubt(page=1, part="P1", staff=1, measure=3, number="4", kind="repeat-sign-unread",
                   detail="nothing was read in this bar")
    drawn_bars.settle([unread], written)
    assert unread.resolved == drawn_bars.SIGN_WRITTEN


def test_a_bar_of_several_repeat_signs_apart_is_not_written_out():
    """Beat repeats: the detector boxes a beat's slash as the same class as a
    bar's sign (NOTES, "Bar-repeat signs": 16 of 30 such bars), and four of
    them across a bar do not play the bar before.  Every sign bar written on
    the finding side and the owner's parts in round 10 held one sign."""
    page = Page()
    page.line(0, [4, 4, 0, 4], first=(4, 4), unread=(2,))
    page.line(1, [4], number=5)
    page.line(2, [4], number=6)
    y = TOP
    for k in range(4):
        x = LEFT + 2 * WIDE + 40 + 60 * k
        page.glyph("Music", SIGN, x, y, 56.0, 20.0)
        page.boxes.append(("mRpt", [x, y - 15, x + 20, y + 15]))
    tree = score([FOUR, FOUR, FOUR], [FOUR], [FOUR])
    written = write(page, tree)
    assert len(measures(tree)) == 5 and not written.put_in
    assert [d["kind"] for d in written.doubts] == ["missing-bars"]


def test_a_bar_repeat_sign_after_a_bar_of_rest_is_said_and_not_written():
    """`repeat_signs.fill` writes out only a bar that holds a note, and so
    does this: a sign after a rest is not one the tests ever saw."""
    page = Page()
    page.line(0, [4, "rest", 0, 4], first=(4, 4), unread=(2,))
    page.line(1, [4, 0, 0], number=5)
    page.line(2, [4], number=8)
    for row, k in ((0, 2), (1, 1), (1, 2)):
        _signed(page, row, k)
    tree = score([FOUR, rest(), FOUR], [FOUR, FOUR, FOUR], [FOUR])
    written = write(page, tree)
    assert len(measures(tree)) == 7 and not written.put_in
    assert [d["kind"] for d in written.doubts] == ["missing-bars"]


def test_a_repeat_the_page_draws_no_thick_line_for_is_taken_out():
    opened = '<barline location="left"><repeat direction="forward"/></barline>'
    page = Page()
    page.line(0, [4, 4, 4], first=(4, 4))
    page.line(1, [4], number=4)
    page.line(2, [4], number=5)
    tree = score([FOUR, opened + FOUR, FOUR], [FOUR], [FOUR])
    write(page, tree)
    assert tree.getroot().find(".//repeat") is None
    page.layer.boxes.append(vector.Box(LEFT + WIDE + 4, TOP - 28, LEFT + WIDE + 11, TOP + 28, True))
    tree = score([FOUR, opened + FOUR, FOUR], [FOUR], [FOUR])
    write(page, tree)
    assert tree.getroot().find(".//repeat") is not None


def test_a_bar_put_in_does_not_spoil_lining_the_file_up_with_the_reading():
    """The server shows a bar on its scan by the first engine's tokens, and a
    bar put in has none."""
    page = Page()
    page.line(0, [4, 4], first=(4, 4))
    page.line(1, [("thick", 3), 4], number=3, unread=(0,))
    page.line(2, [4], number=7)
    tree = score([FOUR, FOUR], [FOUR], [FOUR])
    write(page, tree)
    part = tree.getroot().find("part")
    assert witness.printed_bars(part, 0, 7) == [0, 1, 5, 6]


def test_bars_named_in_words_are_named_by_their_new_numbers():
    told = {"7": "8", "9": "10", "16": "17"}
    assert dropped_bars._retell("bar(s) 7-9, 16 are on one line", told) == \
        "bar(s) 8-10, 17 are on one line"
    assert dropped_bars._retell("crescendo bar 7 to 9, 7/8 and bar 16", told) == \
        "crescendo bar 8 to 10, 7/8 and bar 17"


def _result(tree, tmp_path):
    bars = len(measures(tree))
    return TranscribeResult(
        source="", engine="", musicxml=tmp_path / "o.musicxml", report=tmp_path / "o.json",
        preview=None, measures=bars, parts=[], doubts=[], warnings=[],
        pages=[PageRead(page=1, first_measure=0, measures=bars, parts=1)])


@pytest.fixture
def hooked(monkeypatch):
    """`two_engines.bars_as_drawn` over a page built here."""
    from sheeets import drawn, noteheads, rhythm

    def run(page, tree, doubts, tmp_path, layers=True, front=None, text=None):
        monkeypatch.setattr(noteheads, "page_images", lambda *_: {})
        monkeypatch.setattr(drawn, "layers", lambda *_: {1: page.layer} if layers else {})
        monkeypatch.setattr(rhythm, "load", lambda *_: {1: page.reading()})
        monkeypatch.setattr(two_engines, "_detections", lambda *_: [
            {"cls": name, "xyxy": box, "conf": 1.0} for name, box in page.boxes])
        warnings = []
        main, doubts = two_engines.bars_as_drawn(
            tree, tmp_path, _result(tree, tmp_path), "x.pdf", doubts, front, text, warnings,
            lambda _text: None)
        assert not warnings
        return main, doubts
    return run


def _rest_page():
    page = Page()
    page.line(0, [4, ("thick", 3), 4], first=(4, 4))
    page.line(1, [4], number=6)
    page.line(2, [4], number=7)
    return page, score([FOUR, rest(), FOUR], [FOUR], [FOUR])


def test_every_doubt_text_and_movement_follows_its_bar(hooked, tmp_path):
    page, tree = _rest_page()
    doubts = [Doubt("engines-differ", "bar 1 again", measure=0, number="1", part="P1"),
              Doubt("engines-differ", "as bar 4 has it", measure=3, number="4", part="P1"),
              Doubt("bar-count", "2 bar(s) the page has", page=1)]
    front = {"movements": [{"title": "II", "measure": 3}]}
    text = {"items": [{"text": "Solo", "measure": 4}, {"text": "lost", "measure": None}]}
    main, out = hooked(page, tree, doubts, tmp_path, front=front, text=text)
    assert (out[0].measure, out[0].number) == (0, "1")
    assert (out[1].measure, out[1].number, out[1].detail) == (5, "6", "as bar 6 has it")
    assert out[2].resolved
    assert front["movements"][0]["measure"] == 5
    assert [item["measure"] for item in text["items"]] == [6, None]
    assert main.measures == 7 and main.pages[0].measures == 7
    assert len(measures(tree)) == 7


def test_a_sign_put_in_at_the_wrong_place_gives_way_to_the_drawing(hooked, tmp_path):
    """The ink said that a bar was there, not where: it stood after the last
    bar of its line, whose notes are others than the ones the sign repeats."""
    from sheeets import sign_bars

    page = Page()
    page.line(0, [4, 0, 0, 0, 4], first=(4, 4), unread=(1, 2, 3))
    page.line(1, [4], number=6)
    page.line(2, [4], number=7)
    for k in (1, 2, 3):
        _signed(page, 0, k)
    last = FOUR.replace("<display-step>C", "<display-step>E")
    sign = ('<attributes><measure-style><measure-repeat type="start">1</measure-repeat></measure-style>'
            "</attributes>")
    tree = score([FOUR, last, sign + last], [FOUR], [FOUR])
    measures(tree)[2].set("id", f"{witness.PUT_IN}1")
    doubts = [Doubt("written-as-printed", "bar 3 put in", measure=2, number="3", part="P1", resolved=sign_bars.PUT),
              Doubt("engines-differ", "bar 4 again", measure=3, number="4", part="P1")]
    main, out = hooked(page, tree, doubts, tmp_path)
    now = measures(tree)
    assert len(now) == main.measures == 7
    assert [m.findtext("note/unpitched/display-step") for m in now[:5]] == ["C"] * 4 + ["E"]
    assert all(d.detail != "bar 3 put in" for d in out)
    assert (out[0].measure, out[0].number, out[0].detail) == (5, "6", "bar 6 again")


def test_a_scan_is_not_touched(hooked, tmp_path):
    page, tree = _rest_page()
    before = copy.deepcopy(tree.getroot())
    doubts = [Doubt("bar-count", "2 bar(s) the page has", page=1)]
    main, out = hooked(page, tree, doubts, tmp_path, layers=False)
    assert ET.tostring(tree.getroot()) == ET.tostring(before)
    assert out == doubts and not out[0].resolved and main.measures == 5


def test_a_time_signature_doubt_is_answered_and_one_of_a_key_is_not(hooked, tmp_path):
    page, tree = _rest_page()
    doubts = [Doubt("printed-signature", "the page prints a 3/4 time signature on line 2", page=1),
              Doubt("printed-signature", "the file changes the key here", page=1)]
    _main, out = hooked(page, tree, doubts, tmp_path)
    assert out[0].resolved and not out[1].resolved


def test_a_bar_put_in_at_the_head_of_a_line_keeps_the_line_apart_from_the_one_before():
    """The owner's second part: a rest put in at the head of a line carried its
    break, and since a bar put in is not among the printed bars, the line was
    joined to the line before; no bar of either was given its measure, and
    five let-rings and a pedal line went unread there."""
    tree = score([FOUR, FOUR], [rest(), FOUR, FOUR])
    measures(tree)[2].set("id", "not-read-1")
    part = tree.getroot().find("part")
    printed = witness.printed_bars(part, 0, 5)
    assert 2 not in printed
    assert drawn_bars._file_lines(part, printed) == [[0, 1], [3, 4]]


MARKED = '<direction placement="above"><direction-type><rehearsal>{}</rehearsal></direction-type></direction>'


def _mark(page, text, x, y):
    """A boxed rehearsal mark drawn over the staff whose middle line is at
    `y`, its middle at `x`."""
    top = y - 2 * SPACE - 100       # clear of the bar number
    page.layer.boxes.append(vector.Box(x - 15, top, x + 15, top + 30))
    page.glyph("Text", ord(text), x - 6, top + 24, 24.0, 12.0)


def test_a_rehearsal_mark_over_a_rest_cut_off_a_bar_of_notes_goes_to_the_rest():
    """Campaign round 13 (2026-12-09): rehearsal D is drawn over a rest of 11
    the first engine ran into the bar of notes before it.  The marks are
    placed before the rest is cut off, so D went on the bar of notes, one
    bar early, and the doubt that it had not been written was closed by the
    PDF's text writing it there.  Put on the rest, where it is drawn."""
    page = Page()
    y = page.line(0, [4, 4, ("thick", 11), 4], first=(4, 4))
    page.line(1, [4], number=15)
    page.line(2, [4], number=16)
    _run_together(page, 2)
    _mark(page, "D", LEFT + 2 * WIDE, y)
    tree = score([FOUR, MARKED.format("D") + FOUR + hidden_rest() + CLOSED, FOUR], [FOUR], [FOUR])
    written = write(page, tree)
    now = measures(tree)
    assert [r.text for r in now[2].iter("rehearsal")] == ["D"]
    assert not list(now[1].iter("rehearsal"))
    (moved,) = said(written, drawn_bars.MARK_PUT)
    assert moved["number"] == "3" and "written on bar 2" in moved["detail"]
    assert written.marked == {(1, "D")}


def test_a_rehearsal_mark_over_a_rest_put_in_inside_a_line_is_written_on_it():
    """Campaign round 13: a boxed 42 is drawn over a rest of 8 the first
    engine had no bar for, inside a line; the marks were placed before it
    was put in, the mark had no bar under it and was not written.  Written
    on the rest, and the doubt that said it was not is answered."""
    page = Page()
    page.line(0, [4, 4], first=(4, 4))
    y = page.line(1, [4, ("thick", 3), 4], number=3, unread=(1,))
    page.line(2, [4], number=8)
    _mark(page, "F", LEFT + WIDE, y)
    tree = score([FOUR, FOUR], [FOUR, FOUR], [FOUR])
    written = write(page, tree)
    now = measures(tree)
    assert len(now) == 8 and now[3].findtext("attributes/measure-style/multiple-rest") == "3"
    assert [r.text for r in now[3].iter("rehearsal")] == ["F"]
    assert sum(1 for _ in tree.getroot().iter("rehearsal")) == 1
    (put,) = said(written, drawn_bars.MARK_PUT)
    assert "had not been written" in put["detail"]
    lost = Doubt(kind="rehearsal-marks", page=1, detail="rehearsal mark(s) F are drawn on this page "
                 "over a place the reading has no known bar for (a bar may be missing there); not written")
    drawn_bars.settle([lost], written)
    assert lost.resolved == drawn_bars.MARK_PUT


def test_a_rehearsal_mark_drawn_twice_on_its_page_or_over_a_bar_the_file_had_is_not_moved():
    """Only a mark whose text is drawn once on its page is placed here, and
    only over a bar this step made: the others were placed before, by the
    drawing (`drawn.place_rehearsal_marks`), on bars the file already had."""
    page = Page()
    page.line(0, [4, 4], first=(4, 4))
    y = page.line(1, [4, ("thick", 3), 4], number=3, unread=(1,))
    page.line(2, [4], number=8)
    _mark(page, "B", LEFT + WIDE, y)
    _mark(page, "B", LEFT + 2 * WIDE, y)
    _mark(page, "C", LEFT + WIDE, y - DOWN)
    tree = score([FOUR, MARKED.format("C") + FOUR], [FOUR, FOUR], [FOUR])
    written = write(page, tree)
    now = measures(tree)
    assert len(now) == 8 and not said(written, drawn_bars.MARK_PUT)
    assert [r.text for r in now[1].iter("rehearsal")] == ["C"]


def test_a_rehearsal_mark_is_held_against_the_lines_of_its_own_page_only():
    """A notation program sets every page on one grid, so a mark on one page
    stands where a line of another page stands too.  The first version of
    this step looked at every page's lines and, on a book of parts, put the
    marks of page 3 on the bars of page 1 (seen on the dev read, before any
    measurement); a mark is held against its own page's lines only."""
    one, two = Page(), Page()
    one.line(0, [4, 4], first=(4, 4))
    one.line(1, [4, ("thick", 3), 4], number=3, unread=(1,))
    one.line(2, [4], number=8)
    two.line(0, [4, 4], number=9)
    y = two.line(1, [4, 4], number=11)
    _mark(two, "G", LEFT + WIDE, y)                # over a bar the file had, on page 2
    tree = score([FOUR, FOUR], [FOUR, FOUR], [FOUR], [FOUR, FOUR], [MARKED.format("G") + FOUR, FOUR])
    spans = [PageRead(page=1, first_measure=0, measures=5, parts=1),
             PageRead(page=2, first_measure=5, measures=4, parts=1)]
    written = drawn_bars.as_printed(tree, spans, {1: one.reading(), 2: two.reading()},
                                    {1: one.layer, 2: two.layer}, {1: one.boxes, 2: two.boxes})
    now = measures(tree)
    assert len(now) == 12 and not said(written, drawn_bars.MARK_PUT)
    assert [r.text for r in now[10].iter("rehearsal")] == ["G"]
    assert not list(now[3].iter("rehearsal"))


def test_a_movement_numbered_from_its_own_bar_1_keeps_its_numbers_when_a_rest_before_it_is_shortened():
    """Two bars too many in the first movement are none too many in the
    second, which the page numbers from 1 (2027-01-01)."""
    part = ET.Element("part", id="P1")
    for number in (1, 2, 3, 4, 5, 6, 1, 2, 3):
        measure = ET.SubElement(part, "measure", number=str(number))
        ET.SubElement(ET.SubElement(measure, "note"), "rest")
    bars = part.findall("measure")
    assert drawn_bars._shorten(part, bars[1:5], 2)
    assert [m.get("number") for m in part.findall("measure")] == ["1", "2", "3", "4", "1", "2", "3"]


def test_a_rest_s_number_read_as_two_whole_notes_is_the_rest_it_counts():
    """A 3 touching the staff came back as a chord of two whole notes on four parts of one piece
    (2027-01-01); the rest was one bar with notes in it, and the page was called complete."""
    page = Page()
    page.line(0, [4, ("thick", 3), 4], first=(4, 4))
    page.line(1, [4, 4], number=6)
    page.line(2, [4, 4], number=8)
    chord = note("whole") + note("whole").replace("<note>", "<note><chord/>")
    tree = score([FOUR, chord, FOUR], [FOUR, FOUR], [FOUR, FOUR])
    written = write(page, tree)
    assert len(measures(tree)) == 9
    assert [values(m) for m in measures(tree)[1:4]] == [[], [], []]
    assert measures(tree)[1].findtext("attributes/measure-style/multiple-rest") == "3"
    assert len(said(written, drawn_bars.NUMBER_READ)) == 1 and written.whole == {1}


def test_a_page_whose_rest_is_still_short_is_not_whole():
    """Two bars of the file where the page draws a rest of three: nothing said is settled by it."""
    page = Page()
    page.line(0, [4, ("thick", 3), 4], first=(4, 4))
    page.line(1, [4, 4], number=6)
    page.line(2, [4, 4], number=8)
    tree = score([FOUR, rest(2), FOUR], [FOUR, FOUR], [FOUR, FOUR], metre=(4, 4))
    given = drawn_bars.ruled.lines_of({1: page.layer}, {1: page.boxes}, [1])
    bars = measures(tree)
    placed = [(line, [drawn_bars.Placed(line, bar, 1, row) for bar in line.bars]) for row, line in enumerate(given)]
    of_bar = {id(one.bar): bar for one, bar in zip([p for _l, mine in placed for p in mine], bars)}
    assert drawn_bars._still_short(tree.getroot().find("part"), placed, of_bar) == {1}


def test_the_end_cut_off_a_long_rest_earlier_is_no_stray_bar():
    """`reconcile` cuts a rest of 7 off the notes it was read with; the line
    was then not given to its drawing at all, and a part lost 16 bars of its
    2/2 (2027-01-01)."""
    from types import SimpleNamespace as Line

    from sheeets.reconcile import CUT_OFF

    part = ET.fromstring(
        "<part><measure><attributes><measure-style><multiple-rest>3</multiple-rest></measure-style>"
        f'</attributes></measure><measure/><measure/><measure id="{CUT_OFF}1"/></part>')
    measures = part.findall("measure")
    printed = [drawn_bars.Placed(None, Line(count=3), 1, 0, index=0),
               drawn_bars.Placed(None, Line(count=1), 1, 0, index=0, cut=1)]
    assert drawn_bars._put_in_since(printed, [0], measures, (0, 4)) is printed
    measures[3].set("id", f"{drawn_bars.witness.PUT_IN}9x")      # put in by another step: a stray still
    assert drawn_bars._put_in_since(printed, [0], measures, (0, 4)) is None
