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
    _sign(page, 850)
    tree = _score(A, A, EMPTY)
    doubts = [_unread(2)]
    note = _token("note_quarter", [600, 120, 610, 150])
    filled, _ = _fill(tree, {1: (_reading(_groove(page), [among, note], []), page)}, doubts)
    assert filled == []
    faint = _token("mRpt", among["box"], det=0.6)
    filled, _ = _fill(tree, {1: (_reading(_groove(page), [faint], []), page)}, doubts)
    assert filled == []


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
