"""A barline copisteria's detector saw ends a bar of its reading.

The symbols and staves are the few fields of its own that `bar_ends` reads;
`_segment` of the fake front end is what its own did to the line.
"""

from types import SimpleNamespace as N

from sheeets.recognize import bar_ends

SPACE = 10.0


def _sym(syms, cls, x0, x1, p=.99, y=(100, 140)):
    syms.append(N(i=len(syms), cls=cls, fam=cls.split("_")[0], box=(x0, y[0], x1, y[1]), p=p, synthetic=False,
                  cx=(x0 + x1) / 2, cy=(y[0] + y[1]) / 2))
    return syms[-1]


def _line(syms, x, p=.99, tall=40, cls="barLine_single"):
    return _sym(syms, cls, x - 1, x + 1, p, (120 - tall / 2, 120 + tall / 2))


def _staff(syms, x0, x1, *bars):
    """Bars as the detector drew them: (from, to, how sure)."""
    return N(bars=[_sym(syms, "measure", a, b, p).i for a, b, p in bars], sp=SPACE, y0=100.0, y1=140.0,
             x0=x0, x1=x1)


def _front(cuts):
    """A front end whose own `_segment` keeps only the barlines in `cuts`."""
    def sym(**fields):
        return N(**fields, fam="measure", cx=(fields["box"][0] + fields["box"][2]) / 2,
                 cy=(fields["box"][1] + fields["box"][3]) / 2)

    front = N(Sym=sym, CLS_ID={"measure": 0}, unframe=lambda picture: picture)

    def _segment(syms, staves, system, gray):
        for k in system.staves:
            staff = staves[k]
            xs = [staff.x0, *(x for x in cuts if staff.x0 < x < staff.x1), staff.x1]
            staff.bars = []
            for a, b in zip(xs, xs[1:]):
                syms.append(sym(i=len(syms), cls="measure", post={}, p=0.0, n=0, box=(a, 100.0, b, 140.0),
                                synthetic=True))
                staff.bars.append(len(syms) - 1)

    front._segment = _segment
    return front


def _bars(syms, staff, cuts=(), others=()):
    front = _front(cuts)
    bar_ends.patch(front)
    front._segment(syms, [staff, *others], N(staves=[0]), None)
    return [(round(syms[i].box[0]), round(syms[i].box[2])) for i in staff.bars]


def test_a_pale_double_barline_at_the_end_of_a_bars_box_ends_a_bar():
    # 81 % sure and too pale for a stroke: two bars of eighths were one, and the number after it one too low
    syms = []
    staff = _staff(syms, 0, 600, (0, 298, .99), (302, 600, .99))
    for x in (100, 200, 400, 500):
        _sym(syms, "note_eighth", x, x + 10)
    _line(syms, 300, .5)
    _line(syms, 600)
    assert _bars(syms, staff) == [(0, 300), (300, 600)]


def test_a_barline_seen_faintly_with_no_box_ending_at_it_is_left_alone():
    syms = []
    staff = _staff(syms, 0, 600, (0, 600, .99))
    _sym(syms, "note_eighth", 100, 110)
    _sym(syms, "note_eighth", 500, 510)
    _line(syms, 300, .5)
    assert _bars(syms, staff) == [(0, 600)]


def test_a_staff_whose_lines_are_pale_at_one_end_begins_at_its_clef():
    # the line finder began it at the second barline, 98 % sure, and that barline was lost
    syms = []
    staff = _staff(syms, 305, 600, (302, 600, .99))
    _sym(syms, "clef_perc", 5, 20)
    for x in (100, 200, 400, 500):
        _sym(syms, "note_eighth", x, x + 10)
    _line(syms, 300, .98)
    assert _bars(syms, staff) == [(5, 300), (300, 600)]


def test_a_staff_is_not_made_longer_over_the_one_beside_it():
    # two pages side by side on one sheet
    syms = []
    staff = _staff(syms, 700, 1200, (700, 1200, .99))
    left = _staff(syms, 0, 600, (0, 600, .99))
    _sym(syms, "clef_perc", 5, 20)
    _sym(syms, "note_eighth", 800, 810)
    assert _bars(syms, staff, others=[left]) == [(700, 1200)]


def test_the_last_bar_of_a_line_is_a_bar_though_its_rest_was_not_seen():
    syms = []
    staff = _staff(syms, 0, 600, (0, 300, .99), (300, 600, .7))
    _sym(syms, "note_eighth", 100, 110)
    _line(syms, 300)
    _line(syms, 598, .9)
    assert _bars(syms, staff) == [(0, 300), (300, 600)]


def test_a_signature_that_warns_of_the_next_line_is_no_bar():
    syms = []
    staff = _staff(syms, 0, 360, (0, 300, .99))
    _sym(syms, "note_eighth", 100, 110)
    _line(syms, 300)
    _sym(syms, "meterSig_3_4", 320, 340)
    assert _bars(syms, staff) == [(0, 360)]


def test_a_clef_before_a_repeat_that_opens_is_no_bar():
    syms = []
    staff = _staff(syms, 0, 600, (100, 600, .99))
    _sym(syms, "clef_G", 5, 30)
    _sym(syms, "meterSig_4_4", 40, 60)
    _line(syms, 80, cls="barLine_repeat_start")
    _sym(syms, "note_eighth", 300, 310)
    _line(syms, 598)
    assert _bars(syms, staff) == [(0, 600)]


def test_an_instruments_name_before_the_line_that_opens_the_staff_is_no_bar():
    syms = []
    staff = _staff(syms, 0, 600, (100, 600, .99))
    _line(syms, 100)
    _sym(syms, "clef_F", 110, 130)
    _sym(syms, "note_eighth", 300, 310)
    _line(syms, 598)
    assert _bars(syms, staff) == [(0, 600)]


def test_the_ticks_that_end_a_long_rests_line_are_no_barlines():
    # its thick line was worn away between them, and a rest of 8 came apart into three bars
    syms = []
    staff = _staff(syms, 0, 600, (0, 300, .99), (300, 600, .99))
    _sym(syms, "note_eighth", 100, 110)
    _line(syms, 300)
    _line(syms, 380, tall=20)
    _line(syms, 520, tall=20)
    _line(syms, 598)
    assert _bars(syms, staff) == [(0, 300), (300, 600)]


def test_the_slash_of_a_repeat_sign_by_hand_is_no_barline():
    syms = []
    staff = _staff(syms, 0, 600, (0, 300, .99), (300, 600, .99))
    _sym(syms, "note_eighth", 100, 110)
    _line(syms, 300)
    _sym(syms, "multiRpt", 430, 470, .2)
    _line(syms, 450, .9)
    _line(syms, 598)
    assert _bars(syms, staff) == [(0, 300), (300, 600)]


def test_a_system_of_several_staves_gets_no_bar():
    syms = []
    staves = [_staff(syms, 0, 600, (0, 298, .99), (302, 600, .99)) for _ in range(2)]
    _sym(syms, "note_eighth", 100, 110)
    _sym(syms, "note_eighth", 500, 510)
    _line(syms, 300, .99)
    front = _front(())
    bar_ends.patch(front)
    front._segment(syms, staves, N(staves=[0, 1]), None)
    assert [len(staff.bars) for staff in staves] == [1, 1]


def test_a_double_barline_at_the_staffs_end_closes_the_last_bar_however_faint():
    # two bars of repeat signs at the end of a line were one: the double line stood a little inside, 15 % sure
    syms = []
    staff = _staff(syms, 0, 600)
    _sym(syms, "note_eighth", 50, 60)
    _line(syms, 200)
    _line(syms, 400)
    _sym(syms, "barLine_final", 575, 595, .15)
    assert _bars(syms, staff) == [(0, 200), (200, 400), (400, 600)]


def _picture(line=None, dark=225, upto=140):
    """Five black staff lines on paper of 250, and a thin pale upright at `line`."""
    import numpy as np

    grey = np.full((240, 900), 250, dtype=np.uint8)
    for k in range(5):
        grey[100 + 10 * k:102 + 10 * k] = 20
    if line is not None:
        grey[100:upto, line:line + 2] = np.minimum(grey[100:upto, line:line + 2], dark)
    return grey


def test_an_unbroken_line_in_the_picture_vouches_for_a_barline_seen_faintly():
    """A thin double barline on a pale print, 42 % sure, no box ending at it: the
    two bars beside it were one.  A stem reaches no more than part of the way."""
    def bars(grey):
        syms = []
        staff = _staff(syms, 100.0, 500.0, (100, 500, .8))
        for x in (150, 250, 350, 450):
            _sym(syms, "note_black", x - 5, x + 5)
        _line(syms, 300, .42)
        _line(syms, 500)
        front = _front(())
        bar_ends.patch(front)
        front.unframe(grey)
        front._segment(syms, [staff], N(staves=[0]), None)
        return [round(syms[i].box[2]) for i in staff.bars]

    assert bars(_picture(300)) == [300, 500]
    assert bars(_picture(300, upto=125)) == [500]
    assert bars(_picture()) == [500]


def test_a_long_rest_seen_faintly_is_a_bar_though_nothing_closes_it():
    # 0.31 sure of the rest, no barline at the line's end or a faint one: three long rests were joined to the bar before
    syms = []
    staff = _staff(syms, 0, 900, (0, 300, .99))
    _sym(syms, "mRest_measure", 140, 160)
    _line(syms, 300)
    _sym(syms, "multiRest", 400, 700, .31)
    _sym(syms, "clef_F4", 870, 905, .47)
    assert _bars(syms, staff) == [(0, 300), (300, 900)]
    syms = []
    staff = _staff(syms, 0, 900, (0, 300, .99))
    _sym(syms, "mRest_measure", 140, 160)
    _line(syms, 300)
    assert _bars(syms, staff) == [(0, 900)]


def test_a_long_rest_ends_at_the_line_in_the_picture_where_a_clef_hid_it():
    """A percussion clef before the barline: the detector saw no line, and the
    rest of many bars was one bar with the notes after it."""
    def bars(grey):
        syms = []
        staff = _staff(syms, 100.0, 500.0, (100, 500, .8))
        _sym(syms, "multiRest", 120, 250, .99)
        _sym(syms, "note_half", 330, 342)
        _line(syms, 500)
        front = _front(())
        bar_ends.patch(front)
        front.unframe(grey)
        front._segment(syms, [staff], N(staves=[0]), None)
        return [round(syms[i].box[2]) for i in staff.bars]

    assert bars(_picture(300)) == [300, 500] or bars(_picture(300)) == [301, 500]
    assert bars(_picture()) == [500]
    assert bars(_picture(300, upto=125)) == [500]                # a clef's stroke, a stem


def test_a_barline_hardly_seen_counts_where_the_picture_shows_it_whole():
    """0.06 to 0.26 sure: fourteen on four sets, each printed."""
    def bars(grey, stem=False):
        syms = []
        staff = _staff(syms, 100.0, 500.0, (100, 500, .8))
        for x in (150, 250, 350, 450, *((304,) if stem else ())):
            _sym(syms, "note_black", x - 5, x + 5)
        _line(syms, 301, .06)
        _line(syms, 500)
        front = _front(())
        bar_ends.patch(front)
        front.unframe(grey)
        front._segment(syms, [staff], N(staves=[0]), None)
        return [round(syms[i].box[2]) for i in staff.bars]

    assert bars(_picture(300)) == [301, 500]
    assert bars(_picture()) == [500]
    assert bars(_picture(300), stem=True) == [500]
