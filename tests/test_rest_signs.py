"""Rests of a few bars drawn with the old signs, counted by the signs.

A block two spaces tall is four bars, one filling a space two, a whole rest
one.  On the owner's pieces the signs and the number by them agreed in all 58
bars that have both read, and 26 more had no number read (2026-12-31;
`NOTES.md`, "Rests written with the old signs").
"""
import numpy as np
import pytest

from sheeets import rest_counts, rest_signs
from test_rest_cells import REST, SPACE, TOP, NOTE, barline, head, picture, score, token, written

FOUR, TWO, ONE = 4, 2, 1


def sign(page, x, bars):
    """One old sign, its left side at `x`: where the next may begin."""
    tall, wide = {FOUR: (20, 6), TWO: (10, 6), ONE: (5, 11)}[bars]
    page[TOP + SPACE:TOP + SPACE + tall + 1, x:x + wide] = 0
    return x + wide + 6


def drawn(*bars, at=500, page=None):
    page = picture() if page is None else page
    for one in bars:
        at = sign(page, at, one)
    return page


def count(page, left=310, right=690, known=()):
    found = rest_signs.count(page, left, right, TOP, SPACE, known)
    return found and found[0]


@pytest.mark.parametrize("signs", [(TWO,), (TWO, ONE), (FOUR,), (FOUR, ONE), (FOUR, TWO), (FOUR, TWO, ONE),
                                   (FOUR, FOUR)])
def test_the_signs_are_the_count(signs):
    assert count(drawn(*signs)) == sum(signs)


def test_a_whole_rest_alone_is_no_count_nor_one_a_hand_drew_thick():
    assert count(drawn(ONE)) is None
    page = picture()
    page[TOP + SPACE:TOP + SPACE + 9, 500:513] = 0          # wider than a block, nearly as tall
    assert count(page) is None


def test_a_note_or_a_quarter_rest_beside_them_and_nothing_is_said():
    page = drawn(FOUR, TWO)
    page[TOP + 12:TOP + 38, 600:603] = 0
    assert count(page) is None


def test_worn_staff_lines_and_specks_do_not_stand_in_the_way():
    # two hands' parts on worn copies: 30 of 33 such rests on one of them were
    # refused for dots a pixel or two high (a tenth of a space) in the white of the staff
    page = drawn(FOUR, ONE)
    for k in range(5):
        page[TOP + k * SPACE - 2:TOP + k * SPACE + 3, 320:345:3] = 0     # a line worn ragged
    for x, y in ((350, 4), (380, 15), (420, 26), (600, 35), (640, 6)):
        page[TOP + y, x:x + 4] = 0
    assert count(page) == 5


def test_the_line_a_system_opens_with_is_no_music():
    page = drawn(FOUR, TWO)
    page[TOP:TOP + 4 * SPACE, 311:315] = 0
    assert count(page) == 6
    page[TOP:TOP + 4 * SPACE, 440:444] = 0          # as tall in the middle of the bar: a stem
    assert count(page) is None


def test_a_clef_the_engine_named_does_not_stand_in_the_way():
    page = drawn(TWO)
    page[TOP + 5:TOP + 36, 330:350] = 0
    assert count(page) is None
    assert count(page, known=[(330, TOP + 5, 350, TOP + 36)]) == 2


def test_a_block_for_four_is_not_a_barline():
    assert not rest_signs.is_barline((500, TOP + SPACE, 506, TOP + 3 * SPACE), TOP, SPACE)
    assert rest_signs.is_barline((500, TOP, 502, TOP + 4 * SPACE), TOP, SPACE)


def bars(*middle):
    return [(10, 300, [head(150)]), *middle, (700, 990, [head(850)])]


def test_a_rest_whose_number_is_not_read_is_as_long_as_its_signs_say():
    tree = score(NOTE, REST, NOTE)
    now, doubts, _put = written(tree, bars((300, 700, [token("rest_whole", 520, 531, 110, 115)])),
                                drawn(FOUR, TWO, ONE), {})
    assert len(now) == 9 and now[1].findtext("attributes/measure-style/multiple-rest") == "7"
    assert [d["resolved"] for d in doubts] == [rest_counts.RESOLVED]
    assert "count 7" in doubts[0]["detail"] and "no number" in doubts[0]["detail"]


def test_signs_and_a_number_that_differ_are_a_doubt_and_the_bar_stays():
    tree = score(NOTE, REST, NOTE)
    now, doubts, _put = written(tree, bars((300, 700, [token("rest_whole", 520, 531, 110, 115)])),
                                drawn(FOUR, TWO), {5: 9})
    assert len(now) == 3
    assert [(d["kind"], d["resolved"]) for d in doubts] == [(rest_counts.UNREAD, "")]
    assert "count 6" in doubts[0]["detail"] and "reads 9" in doubts[0]["detail"]


def test_a_bar_cut_in_two_at_a_block_taken_for_a_barline_is_one_rest():
    # Copisteria called the block for four a barline: 7 bars came as an empty
    # bar and one of rest.
    tree = score(NOTE, REST, REST, NOTE)
    page = drawn(FOUR, TWO, ONE)
    block = token("barLine_single", 500, 506, TOP + SPACE, TOP + 3 * SPACE)
    tokens = bars((300, 503, []), (503, 700, [token("rest_whole", 524, 535, 110, 115)]))
    from sheeets.transcribe import PageRead
    from test_rest_cells import numbers, reading
    made = reading(tokens)
    for key, one in made["tokens"].items():                 # the bar before ends at the block
        if one["cls"]["v"] == "barLine_single" and one["box"][0] == 502:
            made["tokens"][key] = block
    rest_counts.as_printed(tree, [PageRead(page=1, first_measure=0, measures=4, parts=1)],
                           {1: made}, {1: page}, numbers({}))
    now = tree.getroot().find("part").findall("measure")
    assert len(now) == 9                                    # a bar, seven of rest, a bar
    assert now[8].find("note/pitch") is not None
