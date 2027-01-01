"""One staff found twice by copisteria's front end is put together.

The staves and symbols are the few fields of its own that `joined` reads.
"""

from types import SimpleNamespace as N

import numpy as np

from sheeets.recognize import one_staff


def _staff(syms, y, x0, x1, *bars, space=18.0):
    """A staff whose bars are boxes from x to x, each with its confidence."""
    at = []
    for a, b, p in bars:
        syms.append(N(box=(a, y - 2 * space, b, y + 2 * space), cx=(a + b) / 2, p=p))
        at.append(len(syms) - 1)
    return N(bars=at, sp=space, y0=y - 2 * space, y1=y + 2 * space, x0=x0, x1=x1, mid=y)


def _spans(syms, staff):
    return [(syms[i].box[0], syms[i].box[2]) for i in staff.bars]


def test_a_staff_found_as_two_rows_of_boxes_is_one():
    # barlines and beams went to one, the notes to the other, and the part
    # under it to a part of its own (a page of a three-stave score)
    syms = []
    first = _staff(syms, 2116, 160, 2272, (160, 900, .9), (900, 2272, .8))
    twice = _staff(syms, 2107, 137, 2273, (165, 890, .6))
    below = _staff(syms, 2320, 160, 2272, (160, 2272, .9))
    out = one_staff.joined(syms, [first, below, twice])
    assert len(out) == 2 and out[1] is below
    assert (out[0].x0, out[0].x1) == (137, 2273)
    assert _spans(syms, out[0]) == [(160, 900), (900, 2272)]    # the surer box of the two


def test_two_staves_that_lie_over_each_other_are_one_however_they_are_level():
    # 27 px apart, 1.6 spaces: a fourth staff in a system of three
    syms = []
    rows = [_staff(syms, y, 167, 2263, (167, 1200, .9), (1200, 2263, .8), space=17.0) for y in (1493, 1698, 1725, 1904)]
    out = one_staff.joined(syms, rows)
    assert [staff.mid for staff in out] == [1493, 1698, 1904]


def test_the_two_halves_of_a_line_are_one_staff_with_the_bars_of_both():
    syms = []
    left = _staff(syms, 2835, 274, 1700, (274, 1000, .9), (1000, 1700, .9))
    right = _staff(syms, 2836, 1709, 2200, (1709, 2200, .9))
    (out,) = one_staff.joined(syms, [left, right])
    assert _spans(syms, out) == [(274, 1000), (1000, 1700), (1709, 2200)]


def test_two_pages_side_by_side_on_one_sheet_keep_their_staves():
    syms = []
    left = _staff(syms, 400, 100, 1000, (100, 1000, .9))
    right = _staff(syms, 401, 1180, 2100, (1180, 2100, .9))
    assert len(one_staff.joined(syms, [left, right])) == 2


def test_one_false_staff_across_the_margin_does_not_make_two_pages_one():
    syms = []
    rows = [_staff(syms, 400 + 200 * k + d, x0, x1, (x0, x1, .9))
            for k in range(3) for d, x0, x1 in ((0, 100, 1000), (1, 1180, 2100))]
    false = _staff(syms, 1100, 300, 1900, (300, 1900, .5))
    assert len(one_staff.joined(syms, [*rows, false])) == 7


def test_a_hole_in_a_line_that_the_other_staves_run_across_is_no_margin():
    # boxes only at the two ends of a snare drum line, 818 px apart: a fourth,
    # empty staff in a system of three, and the line under it a part of its own
    syms = []
    above = _staff(syms, 1494, 198, 2240, (198, 1100, .9), (1100, 2240, .9))
    left = _staff(syms, 1700, 444, 930, (444, 667, .9), (664, 930, .9))
    right = _staff(syms, 1700, 1748, 2240, (1748, 1998, .9), (1998, 2240, .9))
    out = one_staff.joined(syms, [above, left, right])
    assert len(out) == 2
    assert _spans(syms, out[1]) == [(444, 667), (664, 930), (1748, 1998), (1998, 2240)]


def test_staves_of_a_system_are_left_alone():
    syms = []
    staves = [_staff(syms, 400 + 110 * k, 100, 2000, (100, 2000, .9)) for k in range(4)]
    assert one_staff.joined(syms, staves) == staves


def test_patch_wraps_both_ways_of_finding_staves():
    syms = []
    pair = [_staff(syms, 400, 100, 900, (100, 900, .9)), _staff(syms, 402, 905, 1800, (905, 1800, .9))]
    front = N(_staves=lambda syms: list(pair), _ink_staves=lambda gray, syms: list(pair) if gray else None,
              _ink_links=None)
    one_staff.patch(front)
    assert len(front._staves(syms)) == 1
    assert front._ink_staves(None, syms) is None
    pair[:] = [_staff(syms, 400, 100, 900, (100, 900, .9)), _staff(syms, 402, 905, 1800, (905, 1800, .9))]
    assert len(front._ink_staves(True, syms)) == 1


def _gap(*columns):
    """White between two staves at 400 and 500, with ink in columns: (x, from row, to row)."""
    mask = np.zeros((900, 1000), bool)
    for x, y0, y1 in columns:
        mask[y0:y1, x:x + 3] = True
    above, below = _staff([], 400, 100, 900), _staff([], 530, 100, 900)    # white from 436 to 494
    return mask, above, below


def _front(left, bars=0.0, braced=False):
    return N(_staves=None, _ink_staves=None, INK_SPLIT=.4, INK_LINK=.85,
             _ink_links=lambda *_: (left, bars), _braced=lambda *_: braced, _left_span=lambda *_: (60, 120))


def test_the_frame_of_a_letter_between_two_lines_opens_no_system():
    # a part on fifteen lines: a boxed C over one, and the page was two parts
    # its frame is ink enough, and a beam of the line above hangs beside it
    mask, above, below = _gap((66, 466, 492), (90, 466, 492), (96, 438, 444))
    front = _front(.45)
    one_staff.patch(front)
    assert front._ink_links(mask, [], above, below, 100) == (0.0, 0.0)


def test_a_worn_line_from_staff_to_staff_still_opens_a_system():
    mask, above, below = _gap((100, 438, 450), (101, 462, 470), (102, 482, 494))
    front = _front(.5)
    one_staff.patch(front)
    assert front._ink_links(mask, [], above, below, 100) == (.5, 0.0)


def test_staves_a_brace_or_barlines_join_are_left_to_copisteria():
    mask, above, below = _gap()
    for front in (_front(.5, bars=.3), _front(.5, braced=True), _front(.9)):
        was = front._ink_links()
        one_staff.patch(front)
        assert front._ink_links(mask, [], above, below, 100) == was
