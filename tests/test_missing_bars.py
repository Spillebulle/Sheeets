"""Bars the page prints that Copisteria's file does not hold.

No engine here: the detections are built in each test, shaped the way
Copisteria's detector writes them -- a box per barline per staff, a clef box
at the head of each line it saw one on -- and the MusicXML is one part of
plain bars.
"""

import json
from xml.etree import ElementTree as ET

from sheeets import missing_bars
from sheeets.transcribe import PageRead


def _box(cls, x, y0, y1, conf=0.99, width=9):
    return {"cls": cls, "conf": conf, "xyxy": [x, y0, x + width, y1]}


def _staff(y, barlines, clef=True, music=True):
    """One staff 40 px high at `y`: a clef (or none), a note in each bar and
    a barline closing it, at the x of each barline."""
    out = [_box("clef_perc", 20, y, y + 40)] if clef else []
    at = 60
    for x in barlines:
        if music:
            out.append(_box("rest_16th", (at + x) // 2, y, y + 40))
        out.append(_box("barLine_single", x, y, y + 40))
        at = x
    return out


def _score(bars, staves=1):
    body = "".join(
        f'<measure number="{i + 1}">'
        + ("<attributes><divisions>1</divisions>"
           + (f"<staves>{staves}</staves>" if staves > 1 else "") + "</attributes>"
           if i == 0 else "")
        + "<note><rest/><duration>4</duration></note></measure>"
        for i in range(bars))
    return ET.ElementTree(ET.fromstring(
        '<score-partwise version="4.0"><part-list><score-part id="P1">'
        "<part-name>P1</part-name></score-part></part-list>"
        f'<part id="P1">{body}</part></score-partwise>'))


def _pages(tmp_path, *pages):
    folder = tmp_path / "pages"
    folder.mkdir()
    for number, dets in enumerate(pages, start=1):
        (folder / f"page{number:03d}-deskew.dets_v7_2048.json").write_text(json.dumps(dets))
    return folder


FOUR = (400, 800, 1200, 1600)


def test_a_page_whose_file_holds_one_bar_of_the_sixteen_it_shows_is_a_doubt(tmp_path):
    """The snare part that started this (2026-11-11): Copisteria's detector
    found 16 barlines on four lines but a clef on none of them and only three
    measure boxes, and it wrote one bar.  Audiveris could not read the page,
    so nothing else said a word.  Counted line by line, barlines above 0.5
    confidence, the page shows 11 on the photocopy and 10 on the clean
    render, against 14 the piece prints."""
    dets = [d for y in (240, 490, 740, 990) for d in _staff(y, FOUR, clef=False)]
    found = missing_bars.missing_bar_doubts(_score(1), [PageRead(1, 0, 1, 1)],
                                            _pages(tmp_path, dets))
    assert [(d["kind"], d["page"], d["measure"]) for d in found] == [(missing_bars.KIND, 1, None)]
    assert "1 bar" in found[0]["detail"] and "16" in found[0]["detail"]
    assert found[0]["suggestions"]


def test_a_page_whose_bars_all_came_through_is_not_a_doubt(tmp_path):
    dets = [d for y in (240, 490) for d in _staff(y, FOUR)]
    assert missing_bars.missing_bar_doubts(_score(8), [PageRead(1, 0, 8, 1)],
                                           _pages(tmp_path, dets)) == []


def test_one_bar_short_of_the_barlines_level_with_the_clefs_is_a_doubt(tmp_path):
    """Counted level with each clef, the detections matched the truth's bars
    system by system on the pages checked by hand, and every page where the
    file held fewer (25 of 216 cached pages) had really lost a bar or more;
    none of the 216 had the clef count above a file that was right."""
    dets = [d for y in (240, 490) for d in _staff(y, FOUR)]
    found = missing_bars.missing_bar_doubts(_score(7), [PageRead(1, 0, 7, 1)],
                                            _pages(tmp_path, dets))
    assert [d["page"] for d in found] == [1]


def test_two_bars_short_of_the_line_count_alone_is_not_a_doubt(tmp_path):
    """Without clefs only every barline line by line can be counted, and on
    pages whose file was right that came out one or two over (a repeat, a
    double bar) on 8 of 216.  Three over is where it starts to say something."""
    dets = [d for y in (240, 490) for d in _staff(y, FOUR, clef=False)]
    pages = _pages(tmp_path, dets)
    assert missing_bars.missing_bar_doubts(_score(6), [PageRead(1, 0, 6, 1)], pages) == []
    assert len(missing_bars.missing_bar_doubts(_score(5), [PageRead(1, 0, 5, 1)], pages)) == 1


def test_a_barline_seen_twice_and_a_faint_sliver_are_not_bars():
    dets = [*_staff(240, FOUR, clef=False),
            _box("barLine_single", 1605, 240, 280),             # the same barline again
            _box("barLine_single", 1186, 258, 260, conf=0.09, width=32)]   # a flat sliver
    assert missing_bars.line_count(dets, staves=1) == 4


def test_on_two_staves_the_barline_opening_each_staff_is_not_a_bar():
    """On a two-staff system Copisteria detects a barline per staff, the line
    joining the staves at the left included: marimba page 1, 5 a staff on 10
    staves for the 20 bars written."""
    dets = [d for y in (100, 200, 400, 500) for d in _staff(y, (50, *FOUR), music=False)]
    assert missing_bars.line_count(dets, staves=2) == 8


def test_a_page_without_detections_is_not_checked(tmp_path):
    folder = tmp_path / "pages"
    folder.mkdir()
    assert missing_bars.missing_bar_doubts(_score(1), [PageRead(1, 0, 1, 1)], folder) == []


def test_the_check_changes_nothing_in_the_file(tmp_path):
    tree = _score(1)
    before = ET.tostring(tree.getroot())
    dets = [d for y in (240, 490, 740, 990) for d in _staff(y, FOUR, clef=False)]
    missing_bars.missing_bar_doubts(tree, [PageRead(1, 0, 1, 1)], _pages(tmp_path, dets))
    assert ET.tostring(tree.getroot()) == before


def test_each_page_is_checked_on_its_own_bars(tmp_path):
    full = [d for y in (240, 490) for d in _staff(y, FOUR)]
    found = missing_bars.missing_bar_doubts(
        _score(9), [PageRead(1, 0, 8, 1), PageRead(2, 8, 1, 1)], _pages(tmp_path, full, full))
    assert [d["page"] for d in found] == [2]


def _broken(score, starts):
    """Put copisteria's system breaks (as `mark_systems` writes them) into a
    `_score`, at these measure indices."""
    for index, measure in enumerate(score.getroot().find("part").findall("measure")):
        if index in starts:
            ET.SubElement(measure, "print", {"new-system": "yes"})
    return score


def test_a_short_line_is_named_where_the_file_s_lines_line_up_with_the_page_s(tmp_path):
    """The page total says a bar is missing; the line says where to look.  On
    the straightened crooked scan of the fleet (2026-11-11) the file holds 95
    bars and the clefs and barlines show 96, and once its breaks are in, its
    fourth line holds 4 where the page shows 5 -- the line whose first bar,
    clef and all, copisteria dropped.  The doubt names that line and is
    placed at its first bar."""
    dets = [d for y in (240, 490, 740) for d in _staff(y, FOUR)]
    found = missing_bars.missing_bar_doubts(_broken(_score(11), {4, 7}),
                                            [PageRead(1, 0, 11, 1)], _pages(tmp_path, dets))
    assert len(found) == 1
    assert "line 2 (bars 5-7) holds 3" in found[0]["detail"]
    assert (found[0]["measure"], found[0]["number"]) == (4, "5")


def test_two_page_lines_written_as_one_system_are_named_as_a_break_not_placed(tmp_path):
    """Where the file's line holds two of the page's and no break could be
    put between them (`engines.systems_by_alignment`), the doubt says so:
    the page's bar numbers and letters cannot be matched to that line."""
    dets = [d for y in (240, 490, 740) for d in _staff(y, FOUR)]
    found = missing_bars.missing_bar_doubts(_broken(_score(11), {4}),
                                            [PageRead(1, 0, 11, 1)], _pages(tmp_path, dets))
    assert "lines 2-3 of the original (bars 5-11) are one system in the reading" in found[0]["detail"]
    assert "no break" in found[0]["detail"]
    assert found[0]["measure"] == 4


def test_lines_that_do_not_line_up_are_not_named(tmp_path):
    """Without breaks, or with lines that differ from the page's by more than
    a bar each, only the page total is said, as before."""
    dets = [d for y in (240, 490, 740) for d in _staff(y, FOUR)]
    found = missing_bars.missing_bar_doubts(_score(11), [PageRead(1, 0, 11, 1)],
                                            _pages(tmp_path, dets))
    assert "line" not in found[0]["detail"].split("(")[0] and found[0]["measure"] is None


def _line(y, barlines, empty=(), faint=()):
    """One staff with a clef: a rest in every bar but those in `empty`
    (nothing detected there) and `faint` (a rest seen below copisteria's 0.4),
    counting bars from 0."""
    out = [_box("clef_perc", 20, y, y + 40)]
    at = 60
    for bar, x in enumerate(barlines):
        if bar in faint:
            out.append(_box("rest_breve", (at + x) // 2, y, y + 40, conf=0.35))
        elif bar not in empty:
            out.append(_box("rest_16th", (at + x) // 2, y, y + 40))
        out.append(_box("barLine_single", x, y, y + 40))
        at = x
    return out


def test_bars_copisteria_drops_at_a_line_s_edge_are_predicted_from_its_detections():
    """Copisteria's front end drops a first or last stretch of a line with no
    note or rest in it at 0.4 or above (`front._segment`, meant for the staff
    lines running into a margin), and again until a bar with music is
    reached.  A whole-bar rest its detector missed (xylophone-02 page 1, last
    bar: nothing detected at any confidence) or saw as a breve rest at 0.35
    (kit-05 page 1, first bar) goes with it.  Measured on all 27 pages where
    `missing-bars` fired (2026-11-11): the prediction gave copisteria's lines
    exactly on 21; the other six are snare-03 (no clef seen), kit-02 page 1
    (lines printed empty, which the clef count counts as no bars) and
    marimba-04 (two staves, not predicted), each on both inputs."""
    dets = [*_line(240, FOUR, empty={3}), *_line(490, FOUR, faint={0}),
            *_line(740, FOUR, empty={1, 2, 3})]
    assert missing_bars.edge_drops(dets) == [(4, 0, 1), (4, 1, 0), (4, 0, 3)]


def test_a_line_with_nothing_read_in_it_predicts_nothing():
    """The clef count closes no bar before something is printed (a barline
    there opens the line, like a start-repeat), so a line printed empty counts
    no bars -- kit-02 page 1, lines 2 and 3 -- and nothing is predicted for
    it.  Copisteria writes one bar there."""
    dets = _line(240, FOUR, empty={0, 1, 2, 3})
    assert missing_bars.edge_drops(dets) == [(0, 0, 0)]


def test_an_empty_bar_inside_a_line_is_not_dropped():
    dets = _line(240, FOUR, empty={1, 2})
    assert missing_bars.edge_drops(dets) == [(4, 0, 0)]


def test_the_bars_copisteria_dropped_are_named_with_a_candidate_fix(tmp_path):
    """Where the file's lines are exactly the page's less the bars predicted
    dropped, each dropped run is named by the bar it follows or precedes,
    and the suggestion is to put back what the page prints there -- a
    suggestion, not an edit: a missed whole-bar rest, a multi-bar rest, a
    bar-repeat sign and a bar printed empty all look the same from here.  On the percussion benchmark every bar lost this way
    (180 over both inputs, snare-03 and one kit-02 bar apart) held no note in
    the truth."""
    dets = [*_line(240, FOUR, empty={3}), *_line(490, FOUR), *_line(740, FOUR, faint={0})]
    tree = _broken(_score(10), {3, 7})
    before = ET.tostring(tree.getroot())
    found = missing_bars.missing_bar_doubts(tree, [PageRead(1, 0, 10, 1)], _pages(tmp_path, dets))
    assert len(found) == 1
    detail = found[0]["detail"]
    assert "after bar 3 (the end of line 1)" in detail
    assert "before bar 8 (the start of line 3)" in detail
    assert (found[0]["measure"], found[0]["number"]) == (2, "3")
    assert any("1 bar the original prints after bar 3" in s for s in found[0]["suggestions"])
    assert any("before bar 8" in s for s in found[0]["suggestions"])
    assert ET.tostring(tree.getroot()) == before


def test_the_dropped_bars_are_not_named_where_the_file_s_lines_differ_from_the_prediction(tmp_path):
    """A line whose bars went missing some other way (a barline copisteria
    did not believe) is left to the line-by-line naming, as before."""
    dets = [*_line(240, FOUR, empty={3}), *_line(490, FOUR), *_line(740, FOUR)]
    found = missing_bars.missing_bar_doubts(_broken(_score(10), {4, 7}),
                                            [PageRead(1, 0, 10, 1)], _pages(tmp_path, dets))
    assert "the end of line" not in found[0]["detail"]


def test_on_a_file_without_breaks_the_dropped_bars_are_placed_when_the_lines_add_up(tmp_path):
    """kit-02 page 2 (2026-11-11): the file holds 19 bars as one line,
    copisteria's reading having refused its breaks, and the page's lines less
    the bars it drops are [1, 3, 3, 1, 3, 3, 3, 2] = 19.  Split that way, the
    21 bars named are bars the page prints empty; the three empty bars that
    open its last line the clef count does not see either."""
    dets = [*_line(240, FOUR, empty={1, 2, 3}), *_line(490, FOUR)]
    found = missing_bars.missing_bar_doubts(_score(5), [PageRead(1, 0, 5, 1)], _pages(tmp_path, dets))
    assert "3 bars after bar 1 (the end of line 1)" in found[0]["detail"]
    assert found[0]["measure"] == 0


def test_what_the_detector_saw_faintly_in_a_dropped_bar_is_said(tmp_path):
    """The fleet's timpani part, page 1, line 6 (2026-11-11): the line opens
    with a four-bar rest that copisteria's detector saw as multiRest at 0.26,
    under the 0.4 its front end counts, so the bar went and so did all four
    bars of the rest.  Said so, the reader knows to look for a count, not one
    bar."""
    dets = [*_line(240, FOUR), *_line(490, FOUR, empty={0})]
    dets.append(_box("multiRest", 150, 500, 520, conf=0.26, width=100))
    found = missing_bars.missing_bar_doubts(_broken(_score(7), {4}), [PageRead(1, 0, 7, 1)],
                                            _pages(tmp_path, dets))
    assert "1 bar before bar 5 (the start of line 2)" in found[0]["detail"]
    assert "multiRest 0.26" in found[0]["detail"]
    assert any("multi-bar rest" in s for s in found[0]["suggestions"])


def test_a_dropped_bar_with_a_faint_repeat_sign_in_it_is_named_as_a_repeat_sign(tmp_path):
    """Copisteria's front end counts a bar-repeat sign as music only at 0.4
    or above; a line's last bar holding one seen below that is dropped like an
    empty one.  Its detector reported no repeat sign at any confidence on 314
    engraved pages that print none (2026-11-12), so a faint one is worth
    naming: the candidate is the bar before again, not four possibilities."""
    dets = [*_line(240, FOUR, empty={3}), *_line(490, FOUR)]
    dets.append(_box("mRpt", 1380, 250, 270, conf=0.31, width=40))
    found = missing_bars.missing_bar_doubts(_broken(_score(7), {3}), [PageRead(1, 0, 7, 1)],
                                            _pages(tmp_path, dets))
    assert "mRpt 0.31" in found[0]["detail"]
    fix = found[0]["suggestions"][0]
    assert "a bar-repeat sign" in fix and "bar 3 again" in fix
    assert "multi-bar rest" not in fix


def test_on_a_page_with_repeat_signs_a_dropped_bar_is_first_of_all_a_repeat_sign(tmp_path):
    """Measured on the engraved repeat cases (2026-11-12): a sign that ends a
    line was seen by the detector on fewer than half of the lines, and where
    it was not the bar is dropped.  Nothing was seen in such a bar, so it is
    still a suggestion with the other possibilities after it; what the page
    says is that it prints such signs."""
    dets = [*_line(240, FOUR, empty={3}), *_line(490, FOUR)]
    dets.append(_box("mRpt", 600, 500, 520, conf=0.9, width=40))
    found = missing_bars.missing_bar_doubts(_broken(_score(7), {3}), [PageRead(1, 0, 7, 1)],
                                            _pages(tmp_path, dets))
    fix = found[0]["suggestions"][0]
    assert fix.index("a bar-repeat sign") < fix.index("a whole-bar rest")
    assert "copisteria saw 1 on this page" in fix


def test_the_stroke_of_a_repeat_sign_by_hand_is_no_barline():
    line = {"cls": "barLine_single", "conf": 0.39, "xyxy": [2326, 690, 2336, 765]}
    stroke = {"cls": "barLine_single", "conf": 0.36, "xyxy": [536, 699, 578, 751]}
    repeat = {"cls": "barLine_repeatBoth", "conf": 0.9, "xyxy": [900, 690, 950, 765]}
    assert missing_bars.upright([line, stroke, repeat]) == [line, repeat]


def _bar(x0, x1, y=200, conf=0.95):
    return {"cls": "measure", "conf": conf, "xyxy": [x0, y, x1, y + 40]}


def test_a_repeat_right_after_the_time_signature_closes_no_bar():
    """Under a tempo's quarter note it was counted as one, and the page was
    said to lack a bar (two scans).  A bar as narrow that holds a repeat sign
    nobody read has the detector's own box of a bar."""
    line = [*_staff(200, FOUR), _bar(400, 800)]
    opens = [_box("barLine_repeat_start", 55, 200, 240), _box("note_quarter", 40, 170, 189)]
    assert missing_bars.page_counts(line + opens)[0] == 4
    assert missing_bars.page_counts(line + opens + [_bar(32, 54, conf=.5)])[0] == 5


def test_a_stroke_shorter_than_the_staff_closes_no_bar():
    """The slash of a repeat sign, a percussion clef's strokes, the uprights
    of a rest drawn the old way: seven "missing" bars on a page of fifteen."""
    line = [*_staff(200, FOUR), _bar(400, 800)]
    assert missing_bars.page_counts(line + [_box("barLine_single", 600, 210, 231)])[0] == 4
    assert missing_bars.page_counts(line + [_box("barLine_single", 600, 200, 240)])[0] == 5


def test_a_staff_of_one_line_keeps_its_short_barlines():
    low = [_box("clef_perc", 20, 400, 440), *(_box("rest_16th", x - 99, 400, 440) for x in FOUR),
           *(_box("barLine_single", x, 410, 430) for x in FOUR)]
    assert missing_bars.page_counts([*_staff(200, FOUR), _bar(400, 800), *low])[0] == 8
