"""Bar-repeat signs found in a bar's ink, learnt from the page's own signs.

No engine and no scan here: each test draws a staff of one line of bars on
an array -- staff lines, barlines, the sign as a thick slash with a dot each
side, a note, a whole rest -- and builds Copisteria's reading of it with the
boxes it would carry (`rhythm.boxed`), and the MusicXML with the empty bar
written as Copisteria writes it, a measure holding only a `<forward>`.
"""

from xml.etree import ElementTree as ET

import numpy as np

from sheeets import repeat_ink, repeat_signs
from sheeets.transcribe import Doubt, PageRead

TOP, SPACE = 100, 20
MIDDLE = TOP + 2 * SPACE
BOTTOM = TOP + 4 * SPACE
BARLINES = [400, 700, 1000, 1300]
EMPTY = "<forward><duration>4</duration></forward>"


def _n(step="C", rest=False):
    return ("<note>" + ("<rest/>" if rest else
                        f"<unpitched><display-step>{step}</display-step>"
                        "<display-octave>5</display-octave></unpitched>")
            + "<duration>1</duration><voice>1</voice><type>quarter</type></note>")


A = _n("C") * 4
REST = _n(rest=True) * 4


def _score(*measures):
    inner = []
    for i, m in enumerate(measures):
        head = ("<attributes><divisions>1</divisions><time><beats>4</beats>"
                "<beat-type>4</beat-type></time><clef><sign>percussion</sign></clef>"
                "</attributes>") if i == 0 else ""
        inner.append(f'<measure number="{i + 1}">{head}{m}</measure>')
    return ET.ElementTree(ET.fromstring(
        '<score-partwise version="4.0"><part-list><score-part id="P1">'
        '<part-name>P1</part-name></score-part></part-list>'
        f'<part id="P1">{"".join(inner)}</part></score-partwise>'))


def _page(width=1400, scale=1.0):
    page = np.full((int(300 * scale), int(width * scale)), 255.0, dtype=np.float32)
    for k in range(5):
        y = int((TOP + k * SPACE) * scale)
        page[y:y + 2, int(20 * scale):int((BARLINES[-1] + 2) * scale)] = 0
    for x in [100, *BARLINES]:
        page[int(TOP * scale):int(BOTTOM * scale) + 2, int(x * scale):int((x + 3) * scale)] = 0
    return page


def _disc(page, x, y, r):
    yy, xx = np.ogrid[:page.shape[0], :page.shape[1]]
    page[(yy - y) ** 2 + (xx - x) ** 2 <= r * r] = 0


def _sign(page, x, slashes=1):
    """The one-bar sign about x: a thick slash rising to the right through
    the middle of the staff, a dot above left and below right."""
    for s in range(slashes):
        dx = 14 * s
        for t in np.linspace(-1, 1, 200):
            cx, cy = x + dx + 14 * t, MIDDLE - 18 * t
            page[int(cy) - 3:int(cy) + 4, int(cx) - 2:int(cx) + 3] = 0
    _disc(page, x - 13, MIDDLE - 9, 4)
    _disc(page, x + 13 + 14 * (slashes - 1), MIDDLE + 9, 4)
    return [x - 20, MIDDLE - 22, x + 20 + 14 * (slashes - 1), MIDDLE + 22]


def _note(page, x, y=MIDDLE - SPACE // 2):
    page[int(y) - 6:int(y) + 6, x - 8:x + 8] = 0
    page[int(y) - 60:int(y), x + 7:x + 9] = 0
    return [x - 8, y - 60, x + 9, y + 6]


def _whole_rest(page, x):
    page[TOP + SPACE:TOP + SPACE + 9, x - 12:x + 12] = 0
    return [x - 12, TOP + SPACE, x + 12, TOP + SPACE + 9]


def _token(cls, box, det=1.0, real=1.0):
    return {"real": {"det": det, "p": real}, "cls": {"v": cls, "p": 1.0, "det": cls},
            "box": [float(v) for v in box]}


def _reading(*bars):
    """One line: each bar its tokens after its measure token; the closing
    barline of bar k is put in after them."""
    tokens, i = {}, 0
    for b, bar in enumerate(bars):
        tokens[str(i)] = {"cls": {"v": "measure", "p": 1.0},
                          "clef": {"v": "percussion" if b == 0 else None}}
        i += 1
        extra = [_token("clef_perc", [30, TOP + SPACE, 80, BOTTOM - SPACE])] if b == 0 else []
        x = BARLINES[b]
        for token in [*extra, *bar, _token("barLine_single", [x, TOP, x + 3, BOTTOM + 2])]:
            tokens[str(i)] = token
            i += 1
    return {"tokens": tokens, "staves": 1, "systems": 1}


def _spans(count, page=1, first=0):
    return [PageRead(page=page, first_measure=first, measures=count, parts=1)]


def _unread(measure, page=1):
    return Doubt(repeat_signs.UNREAD, "nothing was read in this bar", page=page, part="P1",
                 measure=measure, number=str(measure + 1))


def _groove(page):
    """Bar 1 of the line: four notes, the reading's own."""
    return [_token("note_quarter", _note(page, x)) for x in (160, 220, 280, 340)]


def _fill(tree, pages, doubts):
    count = len(tree.getroot().find("part").findall("measure"))
    spans = [PageRead(page=p, first_measure=0, measures=count, parts=1) for p in pages]
    return repeat_ink.fill(tree, spans, pages, doubts)


def _notes(tree, index):
    return tree.getroot().find("part").findall("measure")[index].findall("note")


def test_an_empty_bar_holding_the_page_s_own_sign_is_written_out_as_the_bar_before():
    """The sign the reading kept surely in bar 2 is the template; bar 3 prints
    the same sign and the reading wrote it empty.  It is written out as
    Copisteria writes out a sign it keeps, and its doubt is answered."""
    page = _page()
    kept = _token("mRpt", _sign(page, 550), det=0.99)
    _sign(page, 850)
    reading = _reading(_groove(page), [kept], [])
    tree = _score(A, A, EMPTY)
    doubts = [_unread(2)]
    filled, looked = _fill(tree, {1: (reading, page)}, doubts)
    assert filled == [(0, 2)]
    assert len(_notes(tree, 2)) == 4
    assert doubts[0].resolved and "prints it elsewhere" in doubts[0].resolved
    assert looked[0]["sign"] and looked[0]["score"] > 0.95


def test_an_empty_bar_holding_a_whole_rest_is_not_written_out():
    """A whole rest the detector missed leaves the bar as empty as a sign
    does; its ink is not the sign's (real scans: at most 0.47)."""
    page = _page()
    kept = _token("mRpt", _sign(page, 550), det=0.99)
    _whole_rest(page, 850)
    tree = _score(A, A, EMPTY)
    doubts = [_unread(2)]
    filled, looked = _fill(tree, {1: (_reading(_groove(page), [kept], []), page)}, doubts)
    assert filled == [] and not doubts[0].resolved
    assert looked[0]["score"] < repeat_ink.MATCH
    assert not _notes(tree, 2)


def test_a_bar_with_nothing_printed_in_it_is_not_a_sign():
    """White paper correlates with nothing: its flatness is held to a floor."""
    page = _page()
    kept = _token("mRpt", _sign(page, 550), det=0.99)
    tree = _score(A, A, EMPTY)
    doubts = [_unread(2)]
    filled, _looked = _fill(tree, {1: (_reading(_groove(page), [kept], []), page)}, doubts)
    assert filled == []


def test_a_sign_with_other_ink_on_the_staff_beside_it_is_not_written_out():
    """A bar of notes the reading put in the wrong bar, or a sign among a
    bar's own notes, is not a bar holding the sign alone."""
    page = _page()
    kept = _token("mRpt", _sign(page, 550), det=0.99)
    _sign(page, 780)
    for x in (860, 910, 960):
        _note(page, x)
    tree = _score(A, A, EMPTY)
    doubts = [_unread(2)]
    filled, looked = _fill(tree, {1: (_reading(_groove(page), [kept], []), page)}, doubts)
    assert filled == [] and looked[0]["extra"] > repeat_ink.EXTRA


def test_a_bar_where_the_detector_saw_a_rest_is_not_written_out_whatever_its_ink():
    """A whole-bar rest the reading set aside is a witness to something
    other than the sign (one real page: 0.90, set aside, in such a bar)."""
    page = _page()
    kept = _token("mRpt", _sign(page, 550), det=0.99)
    box = _sign(page, 850)
    aside = _token("mRest_measure", box, det=0.9, real=0.1)
    tree = _score(A, A, EMPTY)
    doubts = [_unread(2)]
    filled, _looked = _fill(tree, {1: (_reading(_groove(page), [kept], [aside]), page)}, doubts)
    assert filled == []


def test_a_sign_kept_among_notes_or_unsurely_teaches_nothing():
    """A template is a sign the reading kept, the detector was sure of, and
    that stands alone in its bar: a sign among notes is a beat repeat, and a
    faint box may be anything."""
    page = _page()
    among = _token("mRpt", _sign(page, 550), det=0.99)
    note = _token("note_quarter", [600, 120, 610, 150])
    faint = _token("mRpt", among["box"], det=0.6)
    for bar in ([among, note], [faint]):
        assert not repeat_ink.templates({1: (_reading(_groove(page), bar, []), page)})


def test_a_page_without_a_sign_of_its_own_borrows_one_from_a_page_of_the_same_size():
    page_one, page_two = _page(), _page()
    kept = _token("mRpt", _sign(page_one, 550), det=0.99)
    _sign(page_two, 850)
    one = _reading(_groove(page_one), [kept], [])
    two = _reading(_groove(page_two), [_token("note_quarter", _note(page_two, 550))], [])
    shapes = repeat_ink.templates({1: (one, page_one), 2: (two, page_two)})
    assert len(shapes[2]) == 1


def test_a_page_of_another_staff_size_lends_no_sign():
    """The scale is the page's: a sign from a page whose staves are another
    height is not resized across a gap that large."""
    small, big = _page(), _page(scale=1.5)
    kept = _token("mRpt", _sign(small, 550), det=0.99)
    one = _reading(_groove(small), [kept], [])
    two = {"tokens": {"0": {"cls": {"v": "measure", "p": 1.0}, "clef": {"v": "percussion"}},
                      "1": _token("barLine_single", [600, 150, 604, 270])},
           "staves": 1, "systems": 1}
    assert 2 not in repeat_ink.templates({1: (one, small), 2: (two, big)})


def test_two_shapes_of_sign_on_one_page_are_two_templates():
    """One page printed both a one-slash and a two-slash sign, each boxed as
    the one-bar sign (a drawn piece of the backup set): averaged into one
    template, every sign of the page fell to 0.63-0.85."""
    page = _page()
    one = _token("mRpt", _sign(page, 550), det=0.99)
    two = _token("mRpt", _sign(page, 830, slashes=2), det=0.98)
    shapes = repeat_ink.templates({1: (_reading(_groove(page), [one], [two]), page)})
    assert len(shapes[1]) == 2


def test_a_sign_after_a_bar_of_rest_is_not_written_out():
    """As `repeat_signs.fill`: the bar before must hold notes."""
    page = _page()
    _sign(page, 850)
    kept = _token("mRpt", _sign(page, 1150), det=0.99)
    rest = _token("rest_whole", _whole_rest(page, 550))
    tree = _score(A, REST, EMPTY, A)
    doubts = [_unread(2)]
    filled, _ = _fill(tree, {1: (_reading(_groove(page), [rest], [], [kept]), page)}, doubts)
    assert filled == []


def test_a_bar_whose_reading_runs_over_two_barlines_is_not_placed():
    """A reading bar that ends in two barlines holds two printed bars; which
    of them the sign is in is not known from it."""
    page = _page()
    kept = _token("mRpt", _sign(page, 550), det=0.99)
    _sign(page, 850)
    reading = _reading(_groove(page), [kept],
                       [_token("barLine_single", [BARLINES[2], TOP, BARLINES[2] + 3, BOTTOM])])
    tree = _score(A, A, EMPTY)
    doubts = [_unread(2)]
    filled, looked = _fill(tree, {1: (reading, page)}, doubts)
    assert filled == [] and looked[0].get("score") is None


def test_a_resolved_doubt_or_a_bar_no_longer_empty_is_left():
    page = _page()
    kept = _token("mRpt", _sign(page, 550), det=0.99)
    _sign(page, 850)
    reading = _reading(_groove(page), [kept], [])
    tree = _score(A, A, EMPTY)
    done = _unread(2)
    done.resolved = "written out as the bar before: the second engine read a repeat sign"
    assert _fill(tree, {1: (reading, page)}, [done]) == ([], [])
    tree = _score(A, A, A)
    assert _fill(tree, {1: (reading, page)}, [_unread(2)]) == ([], [])


def test_a_sign_just_before_a_bar_of_rest_is_left_to_its_doubt():
    """The run of signs would be closed on the rest bar, and a bar carrying
    that close is not given its printed count of bars (a finding piece lost
    three counts of 3 so); the sign stays a doubt.  The sign before it, whose
    run would close on the empty bar, is written."""
    BARLINES.append(1600)
    try:
        page = _page(width=1700)
        kept = _token("mRpt", _sign(page, 550), det=0.99)
        _sign(page, 850)
        _sign(page, 1150)
        rest = _token("rest_whole", _whole_rest(page, 1450))
        reading = _reading(_groove(page), [kept], [], [], [rest])
        tree = _score(A, A, EMPTY, EMPTY, REST)
        doubts = [_unread(2), _unread(3)]
        filled, looked = _fill(tree, {1: (reading, page)}, doubts)
    finally:
        BARLINES.pop()
    assert filled == [(0, 2)]
    assert doubts[0].resolved and not doubts[1].resolved
    assert [entry.get("rest_after", False) for entry in looked] == [False, True]


# ---------------------------------------------------------------- counted signs


def _count(page, x, y=TOP - 30):
    """A counting number printed over the staff above x: a block of ink the
    size of a digit."""
    page[y - 10:y + 10, x - 6:x + 6] = 0
    page[y - 6:y + 6, x - 2:x + 2] = 255


def _two_bar(measure, page=1):
    return Doubt(repeat_signs.TWO_BAR, "copisteria saw a two-bar repeat sign here",
                 page=page, part="P1", measure=measure, number=str(measure + 1),
                 suggestions=["replace this bar with bars 1 and 2 again"])


def _counted_page(slashes=1, through=False):
    """Bar 1 notes, bar 2 the page's one-bar sign (the template), bar 3 a
    sign with a counting number over it, boxed as a two-bar sign over both."""
    page = _page()
    kept = _token("mRpt", _sign(page, 550), det=0.99)
    box = _sign(page, 850, slashes=slashes)
    _count(page, 850 + 7 * (slashes - 1))
    if through:
        page[TOP:BOTTOM + 2, 856:859] = 0
    sign = _token("multiRpt", [box[0], TOP - 42, box[2], box[3]], det=0.9)
    return page, _reading(_groove(page), [kept], [sign])


def _counted(tree, page, reading, doubts):
    count = len(tree.getroot().find("part").findall("measure"))
    return repeat_ink.counted(tree, _spans(count), {1: (reading, page)}, doubts)


def test_a_two_bar_sign_that_is_a_one_bar_sign_with_a_count_over_it_is_a_one_bar_sign():
    """Percussion parts count a run of one-bar signs with a number over each,
    and the detector calls such a sign a two-bar sign: 77 of the 98 `multiRpt`
    boxes on the backup set's real scans were that, scoring 0.73-1.0 against
    the page's own one-bar sign, the true two- and four-bar signs 0.39-0.57.
    Copisteria wrote the bar before into it, as for a one-bar sign (74 of the
    94 doubts): the bar stays, it joins the bars written out from a sign, and
    the doubt that the reading is a bar short is answered."""
    page, reading = _counted_page()
    tree = _score(A, A, A)
    doubts = [_two_bar(2)]
    done, looked = _counted(tree, page, reading, doubts)
    assert done == [(0, 2)]
    assert doubts[0].resolved and "one-bar repeat sign" in doubts[0].resolved
    assert doubts[0].suggestions == []
    assert looked[0]["score"] >= repeat_ink.MATCH and not looked[0]["empty"]
    assert len(_notes(tree, 2)) == 4


def test_an_empty_bar_under_a_counted_one_bar_sign_is_written_out_as_the_bar_before():
    page, reading = _counted_page()
    tree = _score(A, A, EMPTY)
    doubts = [_two_bar(2)]
    done, looked = _counted(tree, page, reading, doubts)
    assert done == [(0, 2)] and looked[0]["empty"]
    assert len(_notes(tree, 2)) == 4 and doubts[0].resolved


def test_a_sign_with_a_barline_through_it_is_a_two_bar_sign_and_keeps_its_doubt():
    """A two-bar sign stands on the barline between its two bars.  On the real
    scans a column of every two- and four-bar sign's middle was dark over
    0.82-1.0 of the staff's height, a one-bar sign's at most 0.66 (its slash
    and the staff lines), whatever its ink scored."""
    page, reading = _counted_page(through=True)
    tree = _score(A, A, A)
    doubts = [_two_bar(2)]
    done, looked = _counted(tree, page, reading, doubts)
    assert done == [] and not doubts[0].resolved
    assert looked[0]["upright"] >= repeat_ink.UPRIGHT
    assert doubts[0].suggestions == ["replace this bar with bars 1 and 2 again"]


def test_a_two_bar_sign_of_two_slashes_on_its_barline_is_not_taken_for_a_one_bar_sign():
    page, reading = _counted_page(slashes=2, through=True)
    tree = _score(A, A, A)
    doubts = [_two_bar(2)]
    done, _looked = _counted(tree, page, reading, doubts)
    assert done == [] and not doubts[0].resolved


def test_a_counted_sign_over_a_bar_holding_other_notes_keeps_its_doubt():
    """The file's bar is neither the bar before nor empty: something was read
    there, and which is right is the doubt's to say."""
    page, reading = _counted_page()
    tree = _score(A, A, _n("D") * 4)
    doubts = [_two_bar(2)]
    done, looked = _counted(tree, page, reading, doubts)
    assert done == [] and looked == [] and not doubts[0].resolved


def test_a_sign_s_box_is_the_detection_of_its_class_and_confidence_not_of_its_index():
    """Past a point the reading's token keys run a few places off the page's
    detections: on the real scans 60 tokens of 50,965 took another
    detection's box (a two-bar sign at 0.183 the box of the one at 0.19) and
    768 got none, among them 29 two-bar signs the reading kept."""
    dets = [{"cls": "measure", "conf": 0.3, "xyxy": [0, 0, 1, 1]},
            {"cls": "multiRpt", "conf": 0.19, "xyxy": [10, 10, 20, 20]},
            {"cls": "multiRpt", "conf": 0.183, "xyxy": [30, 10, 40, 20]},
            {"cls": "barLine_single", "conf": 0.2, "xyxy": [50, 0, 52, 30]}]
    reading = {"tokens": {
        "1": {"real": {"det": 0.183, "p": 0.9}, "cls": {"v": "multiRpt", "det": "multiRpt"},
              "box": [10, 10, 20, 20]},
        "0": {"real": {"det": 0.19, "p": 0.9}, "cls": {"v": "multiRpt", "det": "multiRpt"}},
        "2": {"real": {"det": 0.2, "p": 0.9}, "cls": {"v": "barLine_single",
                                                     "det": "barLine_single"}}}}
    out = repeat_ink._same_confidence(reading, dets)["tokens"]
    assert out["1"]["box"] == [30, 10, 40, 20]
    assert out["0"]["box"] == [10, 10, 20, 20]
    assert "box" not in out["2"]     # only the signs are looked up again


def test_a_counted_sign_after_a_bar_of_rest_keeps_its_doubt():
    page, reading = _counted_page()
    tree = _score(A, REST, EMPTY)
    doubts = [_two_bar(2)]
    assert _counted(tree, page, reading, doubts) == ([], [])
    assert not doubts[0].resolved


def test_a_page_with_no_sure_sign_has_its_signs_known_by_their_shape():
    """Four scanned pieces of 153 held 70 empty bars with a perfectly clear
    sign and not one the detector was sure of: no template, nothing filled."""
    page = _page()
    groove = _groove(page)
    _sign(page, 550)
    reading = _reading(groove, [], [], [])
    tree = _score(A, EMPTY, EMPTY, REST)
    doubts = [_unread(1), _unread(2)]
    filled, looked = _fill(tree, {1: (reading, page)}, doubts)
    assert filled == [(0, 1)] and looked[0]["shape"]
    assert len(_notes(tree, 1)) == 4 and not _notes(tree, 2)
    assert "by its shape" in doubts[0].resolved and not doubts[1].resolved


def _long_sign(page, barline, strokes=2):
    """A sign over `strokes` bars, its middle on the barline at x."""
    for s in range(strokes):
        x = barline + 1 + 22 * (s - (strokes - 1) / 2)
        for t in np.linspace(-1, 1, 200):
            cx, cy = x + 16 * t, MIDDLE - 18 * t
            page[int(cy) - 3:int(cy) + 4, int(cx) - 4:int(cx) + 5] = 0
    out = 11 * (strokes - 1) + 16
    _disc(page, barline - out, MIDDLE - 9, 5)
    _disc(page, barline + 2 + out, MIDDLE + 11, 5)


B = _n("E") * 4


def _pitches(tree):
    return ["".join(n.findtext("unpitched/display-step") or "r" for n in m.findall("note"))[:1]
            for m in tree.getroot().find("part").findall("measure")]


def test_the_bars_under_a_sign_across_a_barline_are_the_two_bars_before_again():
    page = _page()
    groove = _groove(page)
    _note(page, 550)
    _long_sign(page, 1000)
    reading = _reading(groove, [_token("note_quarter", _note(page, 480))], [], [])
    tree = _score(A, B, EMPTY, EMPTY)
    doubts = [_unread(2), _unread(3)]
    spans = _spans(4)
    assert repeat_ink.longer(tree, spans, {1: (reading, page)}, doubts) == [(0, 2, 2)]
    assert _pitches(tree) == ["C", "E", "C", "E"]
    assert all("bars 1 to 2" in d.resolved for d in doubts)
    repeat_signs.mark_longer(tree, [(0, 2, 2)])
    sign = tree.getroot().find("part").findall("measure")[2].find(
        "attributes/measure-style/measure-repeat")
    assert sign.get("type") == "start" and sign.text == "2"


def test_a_longer_sign_over_a_bar_with_notes_of_its_own_is_left():
    page = _page()
    groove = _groove(page)
    _long_sign(page, 1000)
    reading = _reading(groove, [_token("note_quarter", _note(page, 480))], [], [])
    tree = _score(A, B, _n("G") * 4, EMPTY)
    assert repeat_ink.longer(tree, _spans(4), {1: (reading, page)}, [_unread(3)]) == []


def test_a_longer_sign_after_a_bar_nobody_read_is_left_to_its_doubt():
    page = _page()
    groove = _groove(page)
    _long_sign(page, 1000)
    reading = _reading(groove, [], [], [])
    tree = _score(A, EMPTY, EMPTY, EMPTY)
    doubts = [_unread(k) for k in (1, 2, 3)]
    assert repeat_ink.longer(tree, _spans(4), {1: (reading, page)}, doubts) == []
    assert not any(d.resolved for d in doubts)
