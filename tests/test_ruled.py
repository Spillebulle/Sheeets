"""The bars of each line of a drawn page (`ruled`): counted between its
barlines, and believed only where the bar numbers the page prints add up.

The page is built in each test, as `vector.read` hands one out: staff lines,
barlines and the characters of a music font and a text font at known places,
and the first engine's boxes round some of them.  No PDF and no score.  What
each case was on real paper is in `NOTES.md`, "The last bars".
"""

from dataclasses import replace

from drawn_page import DOWN, HEAD, LEFT, MUSIC, PT, SPACE, TOP, WIDE, Page

from sheeets import ruled, vector


def lines(page):
    return ruled.lines_of({1: page.layer}, {1: page.boxes}, [1])


def test_the_bars_of_a_line_are_the_stretches_between_its_barlines():
    page = Page()
    page.line(0, [4, 4, "rest"], first=(4, 4))
    page.line(1, [4, 4], number=4)
    page.line(2, [4], number=6)
    found = lines(page)
    assert [[bar.count for bar in line.bars] for line in found] == [[1, 1, 1], [1, 1], [1]]
    assert [line.first for line in found] == [1, 4, 6]
    assert all(line.checked for line in found)
    assert found[0].bars[0].metre == (4, 4)


def test_a_thick_line_under_a_number_is_that_many_bars():
    page = Page()
    page.line(0, [4, ("thick", 12), 4], first=(4, 4))
    page.line(1, [4], number=15)
    page.line(2, [4], number=16)
    found = lines(page)
    assert [bar.count for bar in found[0].bars] == [1, 12, 1]
    assert found[0].bars[1].line and found[0].checked


def test_a_line_whose_bars_do_not_come_to_the_next_number_is_not_believed():
    page = Page()
    page.line(0, [4, 4, 4], first=(4, 4))
    page.line(1, [4, 4], number=5)         # the page says four bars came before
    page.line(2, [4], number=7)
    assert [line.checked for line in lines(page)] == [False, True, False]


def test_a_page_that_prints_no_numbers_proves_nothing():
    page = Page()
    page.line(0, [4, 4, 4], first=(4, 4))
    page.line(1, [4, 4])
    assert not any(line.checked for line in lines(page))


def test_a_count_that_is_no_known_digit_is_what_the_numbers_leave():
    page = Page()
    y = page.line(0, [4, ("thick", 4), 4], first=(4, 4))
    count = next(g for g in page.layer.glyphs if g.font == MUSIC and g.y == y - 3 * SPACE)
    page.layer.glyphs.remove(count)
    page.glyph(MUSIC, 900, count.x, count.y)
    page.line(1, [4], number=7)
    page.line(2, [4], number=8)
    assert [bar.count for bar in lines(page)[0].bars] == [1, 4, 1]


def test_digits_are_learned_from_the_detectors_boxes_whatever_their_codes():
    page = Page()
    for row, (upper, lower) in enumerate([(3, 4), (3, 4), (4, 4)]):
        page.line(row, [1], first=(upper, lower))
    moved = {ord("3"): 500, ord("4"): 501}
    page.layer.glyphs = [vector.Glyph(g.font, moved.get(g.code, g.code), g.x, g.y, g.size, g.right)
                         for g in page.layer.glyphs]
    assert ruled.digits({1: page.layer}, {1: page.boxes}) == {(MUSIC, 500): 3, (MUSIC, 501): 4}


def test_a_time_signature_the_detector_has_no_class_for_is_read_from_its_digits():
    """9/16 and 3/16 stand in the part this was made for, and were boxed as
    2/2 or not at all."""
    page = Page()
    page.line(0, [1, 1], first=(4, 4))
    page.metre(LEFT + WIDE + 20, TOP, 9, 16, boxed=False)
    assert [bar.metre for bar in lines(page)[0].bars] == [(4, 4), (9, 16)]


def test_a_stem_as_tall_as_the_staff_is_not_a_barline():
    page = Page()
    y = page.line(0, [4, 4], first=(4, 4))
    page.upright(LEFT + 200, y - 2 * SPACE, y + 2 * SPACE, 0.3)      # as thick as the stems
    assert len(lines(page)[0].bars) == 2


def test_the_ends_of_a_rests_thick_line_are_not_barlines():
    """On one line a barline is two spaces high, and so are the strokes that
    end the thick line of a rest of several bars."""
    page = Page()
    page.line(0, [4, 4], first=(4, 4))
    y = TOP + DOWN
    page.staff(y, LEFT, LEFT + 2 * WIDE, lines=1)
    for x in (LEFT + WIDE, LEFT + 2 * WIDE, LEFT + 80, LEFT + 220):
        page.upright(x, y - SPACE, y + SPACE)
    page.thick(LEFT + 80, LEFT + 220, y, 4)
    page.head(LEFT + WIDE + 80, y)
    assert [bar.count for bar in lines(page)[1].bars] == [4, 1]


def test_a_short_stretch_of_one_line_before_the_five_belongs_to_the_staff():
    """The time signature drawn on it was lost with it."""
    page = Page()
    page.line(0, [4, 4, 4, 4], first=(4, 4))
    y = TOP + DOWN
    page.staff(y, LEFT + 60, LEFT + 2 * WIDE)
    page.staff(y, LEFT, LEFT + 60, lines=1)
    page.metre(LEFT + 10, y, 5, 4, boxed=False)
    for k in range(4):
        page.head(LEFT + 100 + 40 * k, y)
    for k in (1, 2):
        page.upright(LEFT + k * WIDE, y - 2 * SPACE, y + 2 * SPACE)
    assert [bar.metre for bar in lines(page)[1].bars] == [(5, 4), None]


def test_a_repeat_sign_behind_the_clef_does_not_make_a_bar():
    page = Page()
    page.line(0, [4, 4], first=(4, 4))
    y = page.line(1, [4])
    page.line(2, [4])
    page.upright(LEFT + 60, y - 2 * SPACE, y + 2 * SPACE)
    assert [len(line.bars) for line in lines(page)] == [2, 1, 1]


def test_a_time_signature_before_a_repeat_that_opens_a_line_is_the_next_bars():
    """A 4/4 there was dropped with the stretch before the repeat's line, and
    sixteen bars of it stood under the 3/4 before (2027-01-01)."""
    page = Page()
    page.line(0, [1, 1], first=(3, 4))
    y = page.line(1, [4])
    page.line(2, [4])
    page.metre(LEFT + 36, y, 4, 4)
    page.upright(LEFT + 60, y - 2 * SPACE, y + 2 * SPACE)
    assert [bar.metre for line in lines(page) for bar in line.bars] == [(3, 4), None, (4, 4), None]


def _renumbered(page):
    """The digits of the music font in codes of their own, as a browser's PDF
    has them; what they are can only be learned."""
    page.layer.glyphs[:] = [
        replace(g, code=0xF0000 + g.code) if g.font == MUSIC and 48 <= g.code <= 57 else g
        for g in page.layer.glyphs]
    return page


def _rested(*counts):
    """Lines of a 2/4 bar of two notes, a 3/4 bar and a rest of each count,
    with every line's bar number printed; as many time signatures as a 2, a
    3 and a 4 are learned from."""
    page, number = Page(), 1
    for row, count in enumerate(counts):
        page.line(row, [2, 3, ("thick", count)], number=number, first=(2, 4))
        page.metre(LEFT + WIDE + 20, TOP + row * DOWN, 3, 4)
        number += 2 + count
    page.line(len(counts), [2, 2], number=number)
    return _renumbered(page)


def test_a_nought_and_a_one_are_learned_from_rests_the_printed_numbers_prove():
    """No time signature shows a 0.  On the owner's second part 14 rests of
    ten bars and more had no count or half of one, and the file came to 618
    bars of 598 (2026-12-04)."""
    page = _rested(10, 11, 13, 20)
    lines = ruled.lines_of({1: page.layer}, {1: page.boxes})
    assert [[bar.count for bar in line.bars] for line in lines] == [
        [1, 1, 10], [1, 1, 11], [1, 1, 13], [1, 1, 20], [1, 1]]


def test_a_digit_beside_a_character_nobody_knows_is_not_the_count():
    """13 was read as 3, and then the sum proved the rest beside it wrong."""
    page = _rested(13)
    layers, boxes = {1: page.layer}, {1: page.boxes}
    known = {(MUSIC, 0xF0000 + 48 + d): d for d in (2, 3, 4)}
    line = ruled.read(1, page.layer, known, ruled.classes_of(layers, boxes))[0]
    assert [bar.count for bar in line.bars] == [1, 1, None]


def test_the_line_of_a_rest_can_be_one_stroke_as_thick_as_that():
    """Then the number stands over its middle, which a clef and a time
    signature before it push right of the bar's."""
    page = Page()
    page.line(0, [("thick", 5), 4], first=(4, 4))
    box, = page.layer.boxes
    page.layer.boxes.clear()
    page.layer.strokes.append(vector.Stroke(box.x0 + 60, TOP, box.x1 + 60, TOP, 10.0))
    page.layer.glyphs[:] = [replace(g, x=g.x + 60, right=g.right + 60)
                            if abs(g.y - (TOP - 3 * SPACE)) < 1 else g for g in page.layer.glyphs]
    found = ruled.read(1, page.layer, {(MUSIC, 48 + d): d for d in range(10)}, {})[0]
    assert [(bar.count, bar.line) for bar in found.bars] == [(5, True), (1, False)]


def test_on_a_page_of_rests_the_other_staves_barlines_are_not_taken_for_stems():
    """The owner's new part B, page 2: nearly every bar a rest, so the
    uprights off any one staff were mostly the other staves' barlines.  The
    stems' thickness came out as the barlines', the only uprights left on a
    line with a multi-bar rest were the strokes that end its thick line, and
    those are no barlines either: five lines of nine had no bars at all."""
    page = Page()
    page.line(0, [4, "rest", "rest"], first=(4, 4))
    for row in range(1, 4):
        page.line(row, ["rest", "rest", "rest"], number=3 * row + 1)
    y = page.line(4, ["rest", ("thick", 4), "rest"], number=13)
    for x in (LEFT + WIDE + 80, LEFT + WIDE + 220):       # the ends of the thick line
        page.upright(x, y - SPACE, y + SPACE, 0.7)
    page.line(5, ["rest"], number=19)
    page.line(6, ["rest"], number=20)
    found = lines(page)
    assert [bar.count for bar in found[4].bars] == [1, 4, 1]
    assert all(line.checked for line in found)


def test_the_thick_line_that_ends_a_piece_does_not_hide_the_thin_ones_before_it():
    """Where the barlines are as thick as the stems, the last line of a part was
    one bar of four: only the final barline was not a stem."""
    page = Page()
    y = TOP
    page.staff(y, LEFT, LEFT + 3 * WIDE)
    for k in range(1, 4):
        page.head(LEFT + WIDE * (k - 1) + 80, y)
        page.upright(LEFT + WIDE * k, y - 2 * SPACE, y + 2 * SPACE, 0.3)
    page.upright(LEFT + 3 * WIDE + 8, y - 2 * SPACE, y + 2 * SPACE, 2.0)
    (line,) = ruled.staves(page.layer)
    assert [round(a) for a, _b in ruled.barlines(page.layer, line)] == [500, 800, 1100]


def test_a_rests_thick_line_drawn_off_the_middle_line_does_not_split_the_staff():
    """One program draws the bar of a multi-bar rest as a stroke 2.88 pt thick
    whose middle is 0.24 pt under the staff's middle line.  As a row of its
    own it left no five rows evenly spaced, and each staff line was taken for
    a one-line staff (the owner's backup: 10 pages of 9 pieces, 504 measures
    never held against the drawing)."""
    page = Page()
    y = page.line(0, [4, 4, 4], first=(4, 4))
    page.layer.strokes.append(vector.Stroke(LEFT + WIDE + 80, y + 0.24 * PT,
                                            LEFT + WIDE + 220, y + 0.24 * PT, 2.88 * PT))
    found = ruled.staves(page.layer)
    assert [round(line.y) for line in found] == [round(y)]


def test_the_ends_of_a_rests_thick_line_do_not_make_the_barlines_stems():
    """Where the barlines are as thick as most stems, a staff with another,
    thinner upright of its own height keeps only those.  The strokes that end
    a multi-bar rest's thick line were that thinner upright (0.39 pt against
    0.60), so the barlines were left out as stems and then the strokes too:
    the owner's backup, 17 pages of 14 pieces with a line of no bars."""
    page = Page()
    page.line(0, [4, 4], first=(4, 4))
    for k in range(20):                     # stems as thick as the barlines, off the staves
        page.upright(LEFT + 20 * k, TOP + 3 * DOWN, TOP + 3 * DOWN + 3.2 * SPACE)
    y = page.line(1, [4, ("thick", 4), 4], number=3)
    for x in (LEFT + WIDE + 80, LEFT + WIDE + 220):
        page.upright(x, y - SPACE, y + SPACE, 0.33)
    line = next(line for line in ruled.staves(page.layer) if round(line.y) == round(y))
    assert len(ruled.barlines(page.layer, line)) == 3


def test_a_symbol_fonts_digits_are_learned_from_the_counts_the_printed_numbers_prove():
    """A browser's PDF of a Sibelius part gives the Opus font's characters the
    codes of their bytes from U+F000, so its digits are U+F030 to U+F039.  A
    part of rests shows few time signatures, none here, and no digit was
    known: 13 rest counts unread on one part, 9 on another, and none of their
    lines held against the drawing.  The counts the numbers prove name two of
    them, and the others are the font's own codes."""
    page = Page()
    page.line(0, [2])
    page.line(1, [2, ("thick", 11)], number=2)
    page.line(2, [2, ("thick", 10)], number=14)
    page.line(3, [2, ("thick", 7)], number=25)
    page.line(4, [2, 2], number=33)
    page.layer.glyphs[:] = [replace(g, code=0xF000 + g.code)
                            if g.font == MUSIC and 48 <= g.code <= 57 else g
                            for g in page.layer.glyphs]
    known = ruled.digits({1: page.layer}, {1: page.boxes})
    assert known == {(MUSIC, 0xF030 + d): d for d in range(10)}
    assert [[bar.count for bar in line.bars] for line in lines(page)] == [
        [1], [1, 11], [1, 10], [1, 7], [1, 1]]


def test_one_proved_count_is_enough_where_the_characters_code_is_that_digit():
    """A part (a TrueType copy of a music font, its bytes from U+F000) whose
    only count the numbers proved was a 7, at U+F037: the code is the second
    witness, and the font's other digits follow (five counts unread before)."""
    page = Page()
    page.line(0, [2])
    page.line(1, [2, ("thick", 7)], number=2)
    page.line(2, [2, ("thick", 5), ("thick", 2)], number=10)
    page.line(3, [2, 2], number=18)
    page.layer.glyphs[:] = [replace(g, code=0xF000 + g.code)
                            if g.font == MUSIC and 48 <= g.code <= 57 else g
                            for g in page.layer.glyphs]
    assert [[bar.count for bar in line.bars] for line in lines(page)] == [
        [1], [1, 7], [1, 5, 2], [1, 1]]


def test_one_proved_count_in_a_renumbered_font_is_not_enough():
    """Codes of the font's own numbering say nothing of which digit it is."""
    page = Page()
    page.line(0, [2])
    page.line(1, [2, ("thick", 7)], number=2)
    page.line(2, [2, 2], number=10)
    page.layer.glyphs[:] = [replace(g, code=0xF0000 + g.code)
                            if g.font == MUSIC and 48 <= g.code <= 57 else g
                            for g in page.layer.glyphs]
    assert ruled.digits({1: page.layer}, {1: page.boxes}) == {}


def test_a_smufl_fonts_other_digits_follow_the_time_signature_digits_it_shows():
    """Finale's Maestro draws its digits as SMuFL's time signature digits,
    U+E080 to U+E089.  A part on one-line staves showed a 4 and an 8 in its
    time signatures, and its rests of 2, 3 and 7 bars were not read."""
    page = Page()
    page.line(0, [4], first=(4, 4))
    page.line(1, [4, ("thick", 8)], number=2)
    page.line(2, [4, ("thick", 3)], number=11)
    page.line(3, [4, 4], number=15)
    page.layer.glyphs[:] = [replace(g, code=0xE080 + g.code - 48)
                            if g.font == MUSIC and 48 <= g.code <= 57 else g
                            for g in page.layer.glyphs]
    known = ruled.digits({1: page.layer}, {1: page.boxes})
    assert known == {(MUSIC, 0xE080 + d): d for d in range(10)}
    assert [[bar.count for bar in line.bars] for line in lines(page)] == [
        [1], [1, 8], [1, 3], [1, 1]]


def test_a_page_of_one_line_staves_only_has_its_staves_found():
    """No five lines to measure a space by: the barlines crossing each line,
    as far above it as below, give it, half their reach (a one-line staff's
    barline is as tall as a five-line staff's).  The owner's backup: 4 pages
    of 3 pieces, all one-line staves, had no staff found at all."""
    page = Page()
    for row in range(3):
        y = TOP + row * DOWN
        page.staff(y, LEFT, LEFT + 3 * WIDE, lines=1)
        for k in range(1, 4):
            page.upright(LEFT + k * WIDE, y - 2 * SPACE, y + 2 * SPACE)
            page.head(LEFT + (k - 1) * WIDE + 80, y)
    found = ruled.staves(page.layer)
    assert [round(line.y) for line in found] == [round(TOP + row * DOWN) for row in range(3)]
    assert all(abs(line.space - SPACE) < 0.5 for line in found)
    assert [len(ruled.barlines(page.layer, line)) for line in found] == [3, 3, 3]


def test_long_level_lines_no_barline_crosses_are_no_one_line_staves():
    """A rule across a title page, or a line under a heading, is not a staff."""
    page = Page()
    for row in range(3):
        page.staff(TOP + row * DOWN, LEFT, LEFT + 3 * WIDE, lines=1)
    assert ruled.staves(page.layer) == []


def _under(at):
    """`Page.over` drawing the count `at` spaces under the middle line, by its pen."""
    from drawn_page import Page as Drawn

    def over(self, middle, y, count):
        for k, digit in enumerate(str(count)):
            self.glyph(MUSIC, ord(digit), middle - 8 * len(str(count)) + 16 * k, y + at * SPACE)
    return Drawn, over


def test_a_count_printed_under_the_staff_is_read_where_none_is_over_it(monkeypatch):
    """Some publishers print a rest's count under the staff (two of the
    owner's parts, scanned, 2026-12-11).  None of the drawn sets prints one
    there: on them every bar's count is as before (1,400 bars, NOTES)."""
    drawn_class, over = _under(4.5)
    monkeypatch.setattr(drawn_class, "over", over)
    page = Page()
    page.line(0, [4, ("thick", 4), 4], first=(4, 4))
    page.line(1, [4], number=7)
    page.line(2, [4], number=8)
    assert [bar.count for bar in lines(page)[0].bars] == [1, 4, 1]


def test_a_number_between_two_staves_is_the_nearer_staffs(monkeypatch):
    """Staves ten spaces apart: a number whose middle is as near the next
    staff's top line as this one's bottom is still this one's (one count
    printed between two resting staves); one clearly nearer the next staff
    is not."""
    import drawn_page

    monkeypatch.setattr(drawn_page, "DOWN", 10 * SPACE)
    found = []
    for at in (6.0, 7.5):            # middles 5 and 6.5 spaces under: 3 and 4.5 from mine
        drawn_class, over = _under(at)
        monkeypatch.setattr(drawn_class, "over", over)
        page = Page()
        page.line(0, [4, ("thick", 4), 4], first=(4, 4))
        page.line(1, [4], number=7)
        page.line(2, [4], number=8)
        found.append([bar.count for bar in lines(page)[0].bars])
    assert found == [[1, 4, 1], [1, None, 1]]


def _ranged(text, at, count=""):
    """A rest under no number (or `count`) with `text` printed `at` spaces under the middle line."""
    page = Page()
    page.line(0, [4, ("thick", count), 4], first=(4, 4))
    page.line(1, [4], number=40)
    y = TOP + at * SPACE
    middle = LEFT + 1.5 * WIDE
    for k, letter in enumerate(text):
        page.glyph("Words", ord(letter), middle - 5 * len(text) + 10 * k, y, 24.0, 10.0)
    return [bar.count for bar in lines(page)[0].bars]


def test_the_bars_a_rest_stands_for_printed_under_it_are_its_count():
    """One publisher prints "(28-30)" under every rest of many bars; four of the
    owner's pieces have the words in the PDF, one of them 290 times (2026-12-31)."""
    assert _ranged("(28-30)", 4.5) == [1, 3, 1]
    assert _ranged("28\u201330", 4.5) == [1, 3, 1]


def test_a_tempo_over_a_rest_is_not_the_bars_it_stands_for():
    assert _ranged("(70-80)", -4.5) == [1, None, 1]


def test_a_range_and_a_number_that_disagree_are_neither_believed():
    assert _ranged("(28-30)", 4.5, 3)[1] == 3 and _ranged("(28-30)", 4.5, 5)[1] is None


def test_a_page_of_one_line_staves_with_barlines_a_space_either_side_has_its_true_size():
    """Sibelius: the heads' font is four spaces high, so a barline that
    reaches a space either side is not two small ones."""
    page = Page()
    for row in range(3):
        y = TOP + row * DOWN
        page.staff(y, LEFT, LEFT + 3 * WIDE, lines=1)
        for k in range(1, 4):
            page.upright(LEFT + k * WIDE, y - SPACE, y + SPACE)
            page.head(LEFT + (k - 1) * WIDE + 80, y)
    found = ruled.staves(page.layer)
    assert len(found) == 3 and all(abs(line.space - SPACE) < 0.5 for line in found)
    assert [len(ruled.barlines(page.layer, line)) for line in found] == [3, 3, 3]


def test_a_stem_from_the_top_line_to_the_bottom_one_is_no_barline_however_thick():
    """A font whose stems are as thick as its barlines: a head on the top
    line, its stem down, put three bars too many on a line."""
    page = Page()
    y = page.line(0, [4, 4, 4])
    page.head(LEFT + WIDE + 150, y - 2 * SPACE)
    page.upright(LEFT + WIDE + 150, y - 2 * SPACE, y + 2 * SPACE)
    assert [len(line.bars) for line in lines(page)] == [3]


def test_a_time_signature_alone_before_a_repeats_start_is_the_next_bars():
    """3/4, a double barline, 4/4 and the sign that opens a repeat: read as a
    bar of its own, with nothing in it."""
    page = Page()
    y = page.line(0, [4, 4, 4], first=(3, 4))
    page.metre(LEFT + WIDE + 20, y, 4, 4)
    page.upright(LEFT + WIDE + 20 + 4 * SPACE, y - 2 * SPACE, y + 2 * SPACE)
    (found,) = lines(page)
    assert [bar.metre for bar in found.bars] == [(3, 4), (4, 4), None]


def _old_font(page, name="Maestro"):
    """The page set in a font of the layout from before SMuFL, whose black
    head is the byte 0xCF, which a PDF made on a Mac gives as an "œ"."""
    heads = {g.key for g in page.layer.glyphs if g.font == MUSIC and g.code == HEAD}
    page.layer.glyphs[:] = [replace(g, font=name, code=ord("œ") if g.key in heads else g.code) if g.font == MUSIC else g
                            for g in page.layer.glyphs]
    return page


def test_a_time_signature_boxed_once_is_read_in_a_font_whose_layout_is_known():
    """A part with one change to 3/4 had no metre from there on: the vote wants
    two sightings of a digit.  In a font of the old layout a digit is its code."""
    page = Page()
    page.line(0, [3, 3, 3], first=(3, 4))
    assert [bar.metre for bar in lines(page)[0].bars] == [None, None, None]
    assert [bar.metre for bar in lines(_old_font(page))[0].bars][:1] == [(3, 4)]


def test_cut_time_drawn_once_as_one_character_is_read_in_such_a_font():
    """Two parts of one file, 197 bars, had no metre in their drawing, and six
    bars with a lost cross head could not be written from it (2027-01-01)."""
    def cut():
        page = Page()
        page.line(0, [4, 4])
        page.glyph(MUSIC, ord("C"), LEFT + 30, TOP)
        return page

    assert lines(cut())[0].bars[0].metre is None
    assert lines(_old_font(cut()))[0].bars[0].metre == (2, 2)
    assert lines(_old_font(cut(), "Chaconne"))[0].bars[0].metre is None


def test_a_renumbered_font_of_that_name_is_not_taken_for_the_layout():
    page = Page()
    page.line(0, [3, 3, 3], first=(3, 4))
    page = _old_font(page)
    page.layer.glyphs[:] = [replace(g, code=7) if g.code == ord("œ") else g for g in page.layer.glyphs]
    assert lines(page)[0].bars[0].metre is None
