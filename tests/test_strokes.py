"""A roll's stroke on a stem, told from a beam, from the picture.

Copisteria has no class for a tremolo stroke, and Audiveris returns none: of
159 rolls in the engraved percussion keys no file carried a mark, and where
the stroke sits on a beamed note the detector counts it as one more beam --
an eighth read as a sixteenth (`NOTES.md`, "Snare parts, tuplet numbers and
rolls (2026-11-14)").  The pages here are drawn: a head, its stem, beams,
staff lines and strokes as LilyPond prints them, at a staff space of 22 px.
"""

import numpy as np

from sheeets import strokes

SPACE = 22
HEAD = (28, 22)          # a head's box, wide by tall


def _page(width=400, height=300):
    return np.zeros((height, width), dtype=bool)


def _head(ink, x, y):
    """A head with its middle at (x, y); returns its box."""
    w, h = HEAD
    yy, xx = np.ogrid[:ink.shape[0], :ink.shape[1]]
    ink[((xx - x) / (w / 2)) ** 2 + ((yy - y) / (h / 2)) ** 2 <= 1] = True
    return [x - w / 2, y - h / 2, x + w / 2, y + h / 2]


def _stem_up(ink, box, top):
    """A stem up from the head's right side to row `top`; returns its x."""
    x = int(box[2]) - 2
    ink[top:int((box[1] + box[3]) / 2), x:x + 3] = True
    return x


def _bar(ink, x0, x1, y, thick, slope=0.0):
    for x in range(int(x0), int(x1)):
        yy = int(round(y + slope * (x - x0)))
        ink[yy:yy + thick, x] = True


def _lines(ink, top, count=5):
    for k in range(count):
        ink[top + k * SPACE:top + k * SPACE + 2, :] = True


def test_a_short_bar_across_one_stem_is_a_roll_stroke():
    """Measured on the 43 engraved percussion pieces: the stroke crosses the
    stem on both sides by about a third of a head each, is about 0.4 of a
    space thick, and stands clear of the beam."""
    ink = _page()
    box = _head(ink, 100, 200)
    x = _stem_up(ink, box, 100)
    _bar(ink, x - 25, x + 3, 100, 9)              # the beam, to the stem on the left
    _bar(ink, x - 9, x + 12, 140, 9, slope=-0.15)  # the stroke
    assert strokes.across(ink, box, "up") == (1, 1)


def test_a_beam_running_on_to_the_next_stem_is_not_a_roll_stroke():
    ink = _page()
    box = _head(ink, 100, 200)
    x = _stem_up(ink, box, 100)
    _bar(ink, x - 40, x + 60, 100, 9)
    _bar(ink, x - 40, x + 60, 115, 9)             # a second beam: a sixteenth
    assert strokes.across(ink, box, "up") == (0, 2)


def test_a_beam_stub_on_one_side_of_the_stem_is_not_a_roll_stroke():
    """A broken beam is drawn to one side only; a stroke crosses the stem."""
    ink = _page()
    box = _head(ink, 100, 200)
    x = _stem_up(ink, box, 100)
    _bar(ink, x - 40, x + 3, 100, 9)
    _bar(ink, x - 16, x + 3, 130, 9)              # stub, well clear of the beam
    assert strokes.across(ink, box, "up")[0] == 0


def test_a_staff_line_through_the_stem_is_not_a_roll_stroke():
    ink = _page()
    _lines(ink, 110)
    box = _head(ink, 100, 110 + 4 * SPACE - SPACE // 2)
    _stem_up(ink, box, 60)
    assert strokes.across(ink, box, "up")[0] == 0


def test_a_stroke_lying_over_a_staff_line_is_still_found():
    """Three of the misses of the first version: a stroke over the top line
    reads as the line's full width on the rows they share."""
    ink = _page()
    _lines(ink, 110)
    box = _head(ink, 100, 110 + 3 * SPACE)
    x = _stem_up(ink, box, 60)
    _bar(ink, x - 9, x + 12, 106, 9)              # over the line at 110
    assert strokes.across(ink, box, "up")[0] == 1


def test_three_strokes_on_a_quarter_are_counted_three():
    ink = _page()
    box = _head(ink, 100, 220)
    x = _stem_up(ink, box, 120)
    for y in (128, 150, 172):
        _bar(ink, x - 9, x + 12, y, 9, slope=-0.15)
    assert strokes.across(ink, box, "up") == (3, 0)


def test_a_steep_beam_is_not_a_roll_stroke():
    """marimba-02: a beam across two staves at a steep slope cuts the stem in
    short slices on both sides, like a stroke; its ink runs on far past a
    head's width.  18 notes were called rolls before this was looked at."""
    ink = _page()
    box = _head(ink, 150, 250)
    x = _stem_up(ink, box, 60)
    _bar(ink, x - 120, x + 120, 160, 9, slope=-0.45)
    assert strokes.across(ink, box, "up")[0] == 0


def test_a_stem_with_nothing_on_it_has_no_stroke_and_no_beam():
    ink = _page()
    box = _head(ink, 100, 200)
    _stem_up(ink, box, 120)
    assert strokes.across(ink, box, "up") == (0, 0)


def test_a_head_with_no_stem_gives_nothing():
    ink = _page()
    box = _head(ink, 100, 200)
    assert strokes.across(ink, box, "up") is None


def _stem_down(ink, box, bottom, gaps=()):
    """A stem down from the head's left side to row `bottom`, with the rows
    in `gaps` (first, last) left white; returns its x."""
    x = int(box[0])
    ink[int((box[1] + box[3]) / 2):bottom, x:x + 3] = True
    for a, b in gaps:
        ink[a:b, x:x + 3] = False
    return x


def test_three_strokes_close_together_inside_the_staff_are_counted_three():
    """A publisher's side-drum part (2026-11-30): a half note in the third
    space, stem down, three thick strokes inside the staff -- 10 px thick
    and 5 apart at a staff space of 28, one touching a staff line, leaning
    into one another so that no row of bare stem lies between them.  Reading
    the stem row by row found 2 or 3 rolled notes of about 30 on the page;
    counted along the strokes' own slope, 24, and none where none is
    printed."""
    ink = _page()
    _lines(ink, 60)
    box = _head(ink, 100, 60 + SPACE + SPACE // 2)
    x = _stem_down(ink, box, 60 + 5 * SPACE)
    for y in (60 + 2 * SPACE + 3, 60 + 2 * SPACE + 16, 60 + 3 * SPACE + 6):
        _bar(ink, x - 12, x + 16, y + 4, 8, slope=-0.3)
    assert strokes.across(ink, box, "down")[0] == 3


def test_a_stem_a_photocopy_has_broken_is_still_followed():
    """The same part: stems with 6 to 14 rows missing between the staff
    lines.  A stem was only followed over gaps of 2 rows, so most of the
    page's stems were not found and their strokes never looked for."""
    ink = _page()
    box = _head(ink, 100, 100)
    x = _stem_down(ink, box, 180, gaps=[(118, 128)])
    _bar(ink, x - 10, x + 14, 150, 8, slope=-0.2)
    assert strokes.across(ink, box, "down")[0] == 1


def test_a_long_gap_under_a_head_is_not_a_stem():
    ink = _page()
    box = _head(ink, 100, 100)
    _stem_down(ink, box, 180, gaps=[(115, 150)])
    assert strokes.across(ink, box, "down") is None


def test_a_ledger_line_across_a_stem_is_not_a_roll_stroke():
    """Counting along the stroke's slope first called ten notes of the 45
    engraved pieces rolled that are not: nine had the ledger line of the
    next note down crossing their stem, thin and level."""
    ink = _page()
    box = _head(ink, 100, 200)
    x = _stem_up(ink, box, 100)
    _bar(ink, x - 18, x + 18, 170, 2)
    assert strokes.across(ink, box, "up")[0] == 0


def test_a_short_beam_to_a_stem_close_by_is_not_a_roll_stroke():
    """16ths in a triplet stand a head apart: the second beam between two of
    them is no thicker than a stroke and ends a head away on either side.
    One note of the owner's first proofread part was given a roll by it; a
    stroke reaches 0.4 to 0.6 of a head from its stem."""
    ink = _page()
    box = _head(ink, 100, 200)
    x = _stem_up(ink, box, 100)
    for side in (-28, 28):                         # the neighbours' stems
        ink[100:200, x + side:x + side + 3] = True
    _bar(ink, x - 28, x + 31, 100, 9)              # the beam over all three
    _bar(ink, x - 28, x + 31, 118, 7)              # the second beam, stem to stem
    assert strokes.across(ink, box, "up")[0] == 0


def test_a_word_printed_over_the_beam_is_not_a_roll_stroke():
    """Held-out 4, a kit part: "Reff" stands a third of a space above the
    beam of the first cymbal note of a group.  The beam leaves that stem to
    the right only, so its rows are not full across, the stem was followed on
    through it into the letters, and the serifs of two letters crossed the
    column on both sides: 2 notes rolled where the key rolls none, at any
    threshold on the ink that keeps a publisher's thin strokes.  Nothing is
    looked for past a beam."""
    ink = _page()
    box = _head(ink, 100, 200)
    x = _stem_up(ink, box, 60)                     # on through the beam, as a letter's stroke is
    _bar(ink, x, x + 120, 100, 9)                  # the beam, away to the right
    _bar(ink, x - 12, x + 14, 86, 4)               # serifs of the word above it
    assert strokes.across(ink, box, "up")[0] == 0
    plain = _page()
    box = _head(plain, 100, 200)
    x = _stem_up(plain, box, 100)
    _bar(plain, x, x + 120, 100, 9)
    _bar(plain, x - 9, x + 12, 140, 9, slope=-0.15)
    assert strokes.across(plain, box, "up")[0] == 1


# ------------------------------------------------------------ a whole note, which has no stem


def _rolled_whole(count, y=200, over=True, step=16, thick=8, slope=-0.3):
    """A whole note at (100, y) with `count` strokes over or under it."""
    ink = _page()
    _lines(ink, 156)
    box = _head(ink, 100, y)
    for k in range(count):
        at = y - 30 - step * k if over else y + 24 + step * k
        _bar(ink, 86, 115, at, thick, slope)
    return ink, box


def test_strokes_over_or_under_a_whole_note_are_counted():
    """Of 17 whole notes with a roll of three on real parts 12 are found and
    each is three; none of 441 without one is given one."""
    for count in (2, 3):
        for over in (True, False):
            ink, box = _rolled_whole(count, over=over)
            assert strokes.over_whole(ink, box, SPACE) == count


def test_one_mark_over_a_whole_note_is_not_a_roll():
    ink, box = _rolled_whole(1)
    assert strokes.over_whole(ink, box, SPACE) == 0


def test_level_lines_and_lines_that_run_on_are_not_strokes_over_a_whole_note():
    ink, box = _rolled_whole(3, slope=0.0)            # ledger lines, however thick
    assert strokes.over_whole(ink, box, SPACE) == 0
    ink, box = _rolled_whole(0)
    for k in range(2):                                 # a slanted pair of beams over it
        _bar(ink, 40, 160, 168 - 16 * k, 8, -0.3)
    assert strokes.over_whole(ink, box, SPACE) == 0


def test_a_chords_strokes_are_looked_for_outside_it_and_not_between_its_heads():
    """Slanted ledger lines between two heads of a handwritten chord were
    read as a roll of two, the one false roll on eight real parts."""
    ink, box = _rolled_whole(2)
    other = _head(ink, 100, 135)
    assert strokes.over_whole(ink, box, SPACE, [other]) == 0
    assert strokes.over_whole(ink, box, SPACE) == 2


def test_an_accent_at_the_tip_of_a_stem_is_not_a_roll_stroke():
    """Twenty-four accented cymbal notes of one part had a roll of one stroke (2027-01-01): the lower
    arm of the accent touches the stem's end, and crosses it."""
    ink = _page()
    box = _head(ink, 100, 200)
    x = _stem_up(ink, box, 120)
    for k in range(-12, 14):                       # ">" round the stem's tip
        half = int(round(7 * (13 - k) / 25))
        for y in (118 - half, 118 + half):
            ink[y:y + 3, x + k] = True
    assert strokes.across(ink, box, "up")[0] == 0
    _bar(ink, x - 9, x + 12, 155, 9, slope=-0.15)  # and a stroke under it is one still
    assert strokes.across(ink, box, "up")[0] == 1


def test_the_last_stroke_of_a_roll_counts_where_a_hand_ends_its_stem_at_it():
    """Two hand-written rolls of three strokes came to two when a mark at the stem's tip was an accent."""
    ink = _page()
    box = _head(ink, 100, 200)
    x = _stem_up(ink, box, 130)
    for y in (130, 142, 154):
        _bar(ink, x - 9, x + 12, y, 6, slope=-0.15)
    ink[:126, x - 2:x + 3] = False
    assert strokes.across(ink, box, "up")[0] == 3


def test_a_chords_stem_is_found_past_its_outermost_head():
    """The first engine names no stem direction for the heads of a chord, so
    none was looked at and no chord got its roll: 45 of 46 missing rolls of
    two parts, every one silent (2027-01-01)."""
    ink = _page()
    low, high = _head(ink, 100, 240), _head(ink, 100, 180)
    x = _stem_up(ink, low, 100)
    for y in (110, 125, 140):
        _bar(ink, x - 9, x + 12, y, 9, slope=-0.15)
    assert strokes.direction(ink, high, [low]) == "up" == strokes.direction(ink, low, [high])
    assert strokes.across(ink, high, "up", [low])[0] == 3


def test_a_head_with_no_stem_has_no_direction():
    ink = _page()
    assert strokes.direction(ink, _head(ink, 100, 180)) is None
