"""A stretch of one-line staff on a page that has five-line staves too.

A real percussion part changes between the two, between systems and inside
one: the middle line of the staff runs on alone and the other four stop.  On
the first part a person proofread, thirteen such stretches on four of six
pages were read as nothing at all or as five lines, and the file ended fifty
bars short (NOTES.md, "One-line staves on a real part").
"""

import numpy as np

from make_fixture import draw_page, one_line_stretch, staff_tops
from sheeets import render
from sheeets.detect import single

SPACE = 20
PAGE = dict(staves=6, space=SPACE, width=2480, height=3500, top=300, left=250, joined=False)
LEFT, RIGHT = 250, 2480 - 120


def tops():
    return staff_tops(6, SPACE, 3500, 300)


def mixed_page(*stretches, **kwargs):
    """A page of six five-line staves; each of `stretches` is (staff from 0,
    x0, x1, where the percussion clef stands or None)."""
    image = draw_page(**{**PAGE, **kwargs})
    for staff, x0, x1, clef_at in stretches:
        one_line_stretch(image, tops()[staff], SPACE, x0, x1, clef_at=clef_at)
    return np.asarray(image.convert("L"))


def test_a_stretch_of_one_line_inside_a_five_line_system_is_found():
    """The owner's part: a line opens on five lines under a percussion clef
    and goes on, after a double bar, on its middle line alone."""
    image = draw_page(**PAGE)
    one_line_stretch(image, tops()[2], SPACE, LEFT, LEFT + 60, clef_at=LEFT + 20, bars=0,
                     heads=False)                      # the clef, on the line's first stub
    one_line_stretch(image, tops()[2], SPACE, 1200, RIGHT, bars=3)
    found = single.stretches(np.asarray(image.convert("L")))
    long = [s for s in found if s.x1 - s.x0 > 500]
    assert len(long) == 1
    stretch = long[0]
    assert abs(stretch.y_at(1500) - (tops()[2] + 2 * SPACE)) <= 1.5
    assert abs(stretch.x0 - 1200) <= SPACE and abs(stretch.x1 - RIGHT) <= SPACE
    assert stretch.space == SPACE


def test_a_whole_line_alone_among_five_line_staves_is_found_by_its_clef():
    page = mixed_page((3, LEFT, RIGHT, LEFT + 20))
    found = single.stretches(page)
    assert len(found) == 1
    assert found[0].whole and found[0].clef
    assert abs(found[0].y_at(1200) - (tops()[3] + 2 * SPACE)) <= 1.5


def test_a_lone_line_with_no_percussion_clef_on_it_is_not_a_staff():
    """Over 1,032 cached pages of engraved percussion, generated quartets,
    real piano systems and the fleet, 310 lone staff-wide lines passed every
    test but this one: pedal and octave lines, first-ending brackets, a
    system's edge at the top of a cropped image.  None carries a percussion
    clef; all thirteen stretches of the owner's part do."""
    page = mixed_page((3, LEFT, RIGHT, None))
    assert single.stretches(page) == []


def test_a_page_of_five_line_staves_has_no_stretch():
    assert single.stretches(mixed_page()) == []


def test_a_page_with_no_five_line_staff_is_left_to_the_one_line_page_finder():
    page = np.asarray(draw_page(**{**PAGE, "lines": 1}).convert("L"))
    assert single.find(page).one_line_page
    assert single.stretches(page) == []


def test_staff_lines_cut_to_pieces_by_stems_do_not_make_the_middle_line_a_stretch():
    """A run of 32nds under slanted beams on the first page of the proofread
    part: heads and stems every space cut each staff line into pieces too
    short to be told from a ledger line, and the middle line came out as a
    stretch of one line seven spaces long.  A staff line is still ink along
    most of its row, and two rows of that beside the line are a staff."""
    from PIL import ImageDraw

    image = draw_page(**PAGE)
    y = tops()[1]
    draw = ImageDraw.Draw(image)
    for k in range(2):                                   # a percussion clef, on five lines
        left = LEFT + 20 + k * 18
        draw.rectangle([left, y + SPACE, left + 8, y + 3 * SPACE], fill=0)
    for x in range(600, 600 + 14 * SPACE, 18):           # stems through the whole staff
        draw.line([(x, y - SPACE), (x, y + 5 * SPACE)], fill=0, width=3)
    page = np.asarray(image.convert("L"))
    assert single.stretches(page) == []
    # and it is that test which says so
    plain = single._beside
    try:
        single._beside = lambda ink, line, space, along=0.0: (
            plain(ink, line, space, along) * (0 if along else 1))
        assert len(single.stretches(page)) == 1
    finally:
        single._beside = plain


def test_four_lines_are_drawn_round_a_stretch_a_staff_space_apart():
    page = mixed_page((3, LEFT, RIGHT, LEFT + 20))
    drawn = render.staff_round_single_lines(page)
    assert drawn is not page
    middle = int(tops()[3] + 2 * SPACE)
    column = drawn[:, 1000] < 128
    for step in (-2, -1, 1, 2):
        assert column[middle + step * SPACE - 2: middle + step * SPACE + 3].any()
    # and nowhere else on the page
    other = int(tops()[1] + 2 * SPACE)
    assert (drawn[other - 3 * SPACE: other + 3 * SPACE] == page[other - 3 * SPACE: other + 3 * SPACE]).all()


def test_a_barline_printed_a_space_each_way_is_drawn_on_to_the_outer_lines():
    """Inside five lines a one-line staff's barline is half a barline: with
    the lines alone the reader wrote 3 of a line's 5 bars and 2 of another's
    3 on the owner's last page, and all of them with the strokes drawn tall."""
    page = mixed_page((3, LEFT, RIGHT, LEFT + 20))
    drawn = render.staff_round_single_lines(page)
    middle = int(tops()[3] + 2 * SPACE)
    x = int(LEFT + (RIGHT - LEFT) / 3 - 2)                # the stretch's first barline
    dark = (drawn[:, x - 2: x + 3] < 128).any(axis=1)
    assert dark[middle - 2 * SPACE + 3: middle + 2 * SPACE - 2].all()


def test_the_bars_of_a_percussion_clef_are_not_drawn_taller():
    """They are as tall as a barline on one line and three times as thick;
    drawn on to the outer lines they read as a heavy double bar."""
    page = mixed_page((3, LEFT, RIGHT, LEFT + 20))
    drawn = render.staff_round_single_lines(page)
    middle = int(tops()[3] + 2 * SPACE)
    x = LEFT + 20 + 4
    assert not (drawn[middle - 2 * SPACE + 4: middle - SPACE - 3, x] < 128).any()


def test_a_whole_one_line_page_is_left_alone_when_only_stretches_are_wanted():
    page = np.asarray(draw_page(**{**PAGE, "lines": 1}).convert("L"))
    assert render.staff_round_single_lines(page, whole_pages=False) is page
    assert render.staff_round_single_lines(page) is not page


def test_the_staff_finder_counts_a_one_line_system_on_the_page_as_drawn(tmp_path):
    """The printed bar numbers are used only on a page whose systems the
    staff finder and the reading count alike.  It knows five lines: on the
    proofread part it found 8 systems of 11 and 8 of 10 on the two pages with
    whole lines of one, and those pages' numbers were thrown away."""
    from PIL import Image

    from sheeets.pipeline import analyse
    from sheeets.sources import open_source
    from sheeets.transcribe import _StretchesDrawn

    Image.fromarray(mixed_page((3, LEFT, RIGHT, LEFT + 20))).save(tmp_path / "a.png")
    source = open_source(tmp_path)
    _src, as_printed, _dpi = analyse(source, dpi=300.0)
    _src, as_drawn, _dpi = analyse(_StretchesDrawn(source), dpi=300.0)
    assert len(as_printed[0].systems) == 5
    assert len(as_drawn[0].systems) == 6


def test_the_upper_lines_are_not_drawn_through_the_count_over_a_rest_of_several_bars():
    """On one line the count stands close over the thick bar: its foot two
    spaces above the line, where the drawn staff has its top line.  Struck
    through, a 2 and a 3 on the proofread part were read by nothing, and one
    came back from the first engine as a time signature."""
    from PIL import Image, ImageDraw

    image = Image.fromarray(mixed_page((3, LEFT, RIGHT, LEFT + 20)))
    middle = int(tops()[3] + 2 * SPACE)
    draw = ImageDraw.Draw(image)
    draw.rectangle([1000, middle - 60, 1400, middle + 60], fill=255)        # one bar, emptied
    draw.line([(1000, middle), (1400, middle)], fill=0, width=2)
    draw.rectangle([1040, middle - 7, 1360, middle + 7], fill=0)            # the thick bar
    draw.rectangle([1190, middle - 3 * SPACE - 10, 1210, middle - 2 * SPACE + 2], fill=0)  # "2"
    page = np.asarray(image)
    drawn = render.staff_round_single_lines(page)
    top = middle - 2 * SPACE
    assert (drawn[top - 2: top + 3, 1185:1215] == page[top - 2: top + 3, 1185:1215]).all()
    assert (drawn[top - 2: top + 3, 1080:1120] < 128).any(axis=0).all()     # drawn beside it
    low = middle + 2 * SPACE
    assert (drawn[low - 2: low + 3, 1170:1230] < 128).any(axis=0).all()     # and under it


def test_the_uprights_that_end_a_rest_of_several_bars_are_not_drawn_taller():
    """As tall as a barline on one line and as thin: drawn on to the outer
    lines each read as one, and the first line of a part that had been right
    came back with four empty bars too many."""
    from PIL import Image, ImageDraw

    image = Image.fromarray(mixed_page((3, LEFT, RIGHT, LEFT + 20)))
    middle = int(tops()[3] + 2 * SPACE)
    draw = ImageDraw.Draw(image)
    draw.rectangle([1000, middle - 60, 1400, middle + 60], fill=255)
    draw.line([(1000, middle), (1400, middle)], fill=0, width=2)
    draw.rectangle([1040, middle - 7, 1360, middle + 7], fill=0)            # the thick bar
    for x in (1038, 1361, 1390):                                # its two ends, and a barline
        draw.rectangle([x, middle - SPACE, x + 1, middle + SPACE], fill=0)
    drawn = render.staff_round_single_lines(np.asarray(image))

    def tall(x):
        return bool((drawn[middle + SPACE + 3: middle + 2 * SPACE - 3, x: x + 2] < 128).any())
    assert [tall(x) for x in (1038, 1361, 1390)] == [False, False, True]
