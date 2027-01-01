"""Finding a staff printed on one line: snare and other unpitched parts.

Neither engine reads one.  On the engraved snare parts the one-line pieces
lost 663 of 1,254 lost notes (NOTES.md, "Snare parts, tuplet numbers and
rolls"), and the page has to say which lines are one-line staves before
anything can be done about it.
"""

import numpy as np

from make_fixture import draw_page
from sheeets.detect import single

SPACE = 20


def one_line_page(**kwargs):
    options = dict(staves=6, space=SPACE, width=2480, height=3500, top=300, left=250,
                   joined=False, lines=1)
    options.update(kwargs)
    return np.asarray(draw_page(**options).convert("L"))


def middle_lines(page_kwargs):
    """Where draw_page put the middle line of each staff."""
    staves, top, height = page_kwargs["staves"], page_kwargs["top"], page_kwargs["height"]
    gap = (height - 2 * top - staves * 4 * SPACE) / max(staves - 1, 1)
    return [top + s * (4 * SPACE + gap) + 2 * SPACE for s in range(staves)]


def test_every_line_with_no_partner_lines_is_found_as_a_one_line_staff():
    found = single.find(one_line_page())
    wanted = middle_lines(dict(staves=6, top=300, height=3500))
    assert found.staves == 0
    assert len(found.lines) == 6
    for line, y in zip(found.lines, wanted):
        assert abs(line.y_at(1200) - y) <= 1.5


def test_the_head_height_is_measured_off_the_heads_on_the_line():
    """The lines are drawn a head's height apart: the experiment that brought
    back 618 of 664 notes used the median height of the detector's heads,
    21-22 px on every engraved page at 300 dpi."""
    found = single.find(one_line_page())
    assert abs(found.head - SPACE) <= 2


def test_hollow_heads_are_measured_whole_not_by_their_outline():
    """Half notes: the line runs through the middle of an outline, and measured
    as the run of ink through the line a hollow head is half as tall -- 10 px
    against 21 on the engraved triangle part before its holes were filled."""
    found = single.find(one_line_page(hollow=True))
    assert len(found.lines) == 6
    assert abs(found.head - SPACE) <= 2


def test_a_five_line_staff_holds_no_single_line():
    page = np.asarray(draw_page(staves=6, space=SPACE, width=2480, height=3500,
                                top=300, joined=False).convert("L"))
    found = single.find(page)
    assert found.staves == 6
    assert found.lines == []


def test_a_page_with_five_line_staves_is_not_a_one_line_page():
    """Measured over 384 pages of the engraved sets and the fleet: every line
    standing alone on a page with five-line staves was something else (a long
    beam, a staff the comb half missed, a rule) -- 20 of them on 15 pages."""
    page = np.asarray(draw_page(staves=6, space=SPACE, width=2480, height=3500,
                                top=300, joined=False).convert("L")).copy()
    alone = np.asarray(draw_page(staves=1, space=SPACE, width=2480, height=700, top=300,
                                 joined=False, lines=1).convert("L"))
    page[2800:3500] = np.minimum(page[2800:3500], alone)
    found = single.find(page)
    assert found.staves == 6
    assert not found.one_line_page


def test_a_rule_with_no_music_on_it_is_not_a_staff():
    page = np.full((3500, 2480), 255, dtype=np.uint8)
    page[1000:1003, 250:2360] = 0
    found = single.find(page)
    assert not found.one_line_page


def test_a_tilted_one_line_staff_is_followed_along_its_slope():
    tilted = one_line_page(skew_deg=0.4)
    found = single.find(tilted)
    assert len(found.lines) == 6
    assert all(abs(line.b - np.tan(np.radians(0.4))) < 0.002 for line in found.lines)


def test_a_one_line_staff_with_nothing_but_a_rest_on_it_is_still_a_staff():
    """The last line of the engraved snare-03 holds a multi-bar rest and its
    barlines and nothing else (one head-shaped mark); without it Copisteria
    would be given a page whose last system it cannot read."""
    page = one_line_page(staves=3, height=1500).copy()
    lines = middle_lines(dict(staves=3, top=300, height=1500))
    y = int(lines[-1])
    page[y - 3 * SPACE:y + 3 * SPACE, 200:2480] = 255
    page[y - 1:y + 2, 250:2360] = 0                   # the line
    page[y - SPACE:y + SPACE, 1200:1204] = 0          # two barlines
    page[y - SPACE:y + SPACE, 2356:2360] = 0
    page[y:y + 12, 1500:1540] = 0                     # a rest's bar under it
    found = single.find(page)
    assert found.one_line_page
    assert len(found.lines) == 3


def test_a_line_with_a_partner_line_a_head_away_is_not_alone():
    """On 11 of 200 real piano systems (OLiMPiC, spent) the comb found no staff
    -- the lines scanned 6.0-6.8 px thick, past its 6 -- and one thinner line
    of a staff came out alone; its partners were there, 0.8-0.9 of a head
    away, too thick to be counted as staff lines."""
    page = one_line_page(staves=3, height=1500).copy()
    y = int(middle_lines(dict(staves=3, top=300, height=1500))[0])
    page[y + SPACE - 4:y + SPACE + 4, 250:2360] = 0     # a partner, 8 px thick
    found = single.find(page)
    assert len(found.lines) == 2
    assert all(abs(line.y_at(1200) - y) > SPACE for line in found.lines)


def test_lines_with_few_heads_on_them_do_not_make_a_one_line_page():
    """Those piano systems' lone lines carried 0 to 6 heads between them; the
    engraved one-line pages carry 16 to 31 a line on average."""
    found = single.find(one_line_page(bars=3))
    assert found.lines and not found.one_line_page


# A page of rests: the thick bars cut the line to pieces and leave no heads to
# count.  On ten real parts with one-line staves the finder of heads took five
# pages for no music at all, and on pages it did take it left out the lines
# that were rests from end to end (8 of 9, on three of them).


def line_of_rests(page, y, clef=True, x0=200, x1=2200, five=False, space=SPACE):
    for k in (-2, -1, 0, 1, 2) if five else (0,):
        page[y + k * space - 1:y + k * space + 2, x0:x1] = 0
    if clef:
        for x in (x0 + 30, x0 + 50):
            page[y - space:y + space + 1, x:x + 10] = 0
    step = (x1 - x0 - 200) // 4
    for k in range(4):                                       # a rest of many bars, then its barline
        at = x0 + 200 + k * step
        page[y - 5:y + 6, at:at + step - 45] = 0
        page[y - space:y + space + 1, at + step - 20:at + step - 17] = 0


def paper(height=3500):
    return np.full((height, 2480), 255, dtype=np.uint8)


def test_a_line_of_nothing_but_rests_is_a_staff_by_its_clef():
    page = paper()
    for y in (600, 900, 1200):
        line_of_rests(page, y)
    found = single.find(page)
    assert found.one_line_page and found.clefs
    assert [round(line.y_at(1200)) for line in found.lines] == [600, 900, 1200]
    assert abs(found.head - SPACE) <= 1                      # the clef is two spaces tall
    assert all(line.x0 <= 205 and line.x1 >= 2190 for line in found.lines)


def test_the_same_line_with_no_clef_is_nothing():
    page = paper()
    for y in (600, 900, 1200):
        line_of_rests(page, y, clef=False)
    assert not single.find(page).one_line_page


def test_a_percussion_clef_on_five_lines_is_not_a_one_line_staff():
    page = paper()
    for y in (600, 900, 1200):
        line_of_rests(page, y, five=True)
    assert not single.find(page).one_line_page
    assert single.stretches(page) == []


def test_a_line_of_rests_among_five_line_staves_is_found():
    page = np.asarray(draw_page(staves=6, space=SPACE, width=2480, height=3500,
                                top=300, joined=False).convert("L")).copy()
    page[3230:] = 255
    begins = int(np.flatnonzero((page[300:2000] < 128).mean(axis=0) > 0)[0])
    line_of_rests(page, 3400, x0=begins)
    assert [round(s.y_at(1200)) for s in single.stretches(page)] == [3400]
    page[3230:] = 255
    line_of_rests(page, 3400, x0=begins + 4 * SPACE)      # a trill's line, a pedal's
    assert single.stretches(page) == []


def _pale(page, y):
    """The thin line at `y` printed pale: some columns of it under the cut of 160, most over."""
    thin = (page[y - 2] > 128) & (page[y] < 128)
    grey = np.where(np.arange(page.shape[1]) % 40 < 12, 150, 168).astype(np.uint8)
    for row in (y - 1, y, y + 1):
        page[row, thin] = grey[thin]


def test_a_pale_line_is_followed_from_its_clef_to_its_end():
    # one line of five got no staff, and the numbers printed over the page's
    # lines were matched to the wrong ones: a rest came back as 79 bars
    page = paper()
    for y in (600, 900, 1200):
        line_of_rests(page, y)
    _pale(page, 900)
    found = single.find(page)
    assert [round(line.y_at(1200)) for line in found.lines] == [600, 900, 1200]
    assert all(line.x0 <= 205 and line.x1 >= 2190 for line in found.lines)


def test_a_pale_five_line_staff_is_not_taken_for_one_line():
    page = paper()
    for y in (600, 900, 1200):
        line_of_rests(page, y, five=True)
        for k in (-2, -1, 1, 2):
            _pale(page, y + k * SPACE)
    assert not single.find(page).one_line_page


def test_a_line_alone_on_a_grey_and_grainy_page_is_still_found():
    # one line on a scan's last page: one per cent of it is darker than 220 by its grain
    rng = np.random.default_rng(1)
    page = paper()
    line_of_rests(page, 500)
    page = np.clip(page.astype(float) * 0.9 + rng.normal(4, 5, page.shape), 0, 255).astype(np.uint8)
    (line,) = single.find(page).lines
    assert abs(line.x0 - 200) <= 5 and abs(line.x1 - 2200) <= 5


def test_a_staff_bent_a_little_keeps_its_five_lines():
    """The lines fitted straight drift half a space off a bent staff by its
    end, and its last bar was read on one line (2027-01-01)."""
    page = paper(900)
    for x in range(200, 2300):
        y = 400 + (0 if x < 1500 else round((x - 1500) * 0.7 * SPACE / 800))
        for k in (-2, -1, 0, 1, 2):
            page[y + k * SPACE - 1:y + k * SPACE + 2, x] = 0
    thin = single._thin_rows(single.binarise(page, 160), SPACE)
    line = single.SingleLine(a=400.0, b=0.0, x0=200, x1=2299, thickness=3.0)
    assert (single._beside(thin, line, SPACE)[1700:] < 2).mean() > 0.5
    assert single._five_lines(thin, line, 1700, 2099, SPACE)
    page[350:390] = 255
    page[410:500] = 255                                    # and where one line is left, it is one
    thin = single._thin_rows(single.binarise(page, 160), SPACE)
    assert not single._five_lines(thin, line, 200, 1200, SPACE)


def test_a_clef_with_no_line_beside_it_is_no_clef_of_a_staff():
    """2027-01-01: two strokes of a cover's drawing, and of the numerals in a
    list of players, had a clef's shape, and both pages were said to be music
    that was not read."""
    page = paper()
    line_of_rests(page, 600)
    ink = single.binarise(page, 160)
    (clef,) = single.clefs(ink)
    assert single.ruled_beside(ink, clef)
    ink[:, int(clef[1]) + 4:] = False
    assert not single.ruled_beside(ink, clef)
