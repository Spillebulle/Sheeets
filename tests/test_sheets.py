"""The printed pages on one sheet: cards in frames, facing pages, and the many
sheets that are one page and must not be cut."""

import numpy as np
import pytest
from make_fixture import draw_page
from PIL import Image, ImageDraw

from sheeets import sheets


def card(width=900, height=560, notes=(1, 3), staves=4, name="SNARE", lines=5, joined=False):
    page = draw_page(staves=staves, space=8, width=width, height=height, top=130, left=60,
                     right_margin=50, bars=6, note_rows=notes, joined=joined, lines=lines)
    draw = ImageDraw.Draw(page)
    draw.text((60, 40), name, fill=0)
    draw.text((width // 2 - 60, 40), "A TITLE OF ITS OWN", fill=0)
    return page


def framed(page):
    out = Image.new("L", (page.width + 20, page.height + 20), 255)
    out.paste(page, (10, 10))
    ImageDraw.Draw(out).rectangle([2, 2, out.width - 3, out.height - 3], outline=0, width=3)
    return out


def sheet_of(top, bottom, width=1275, height=1650):
    out = Image.new("L", (width, height), 255)
    out.paste(top, (30, 30))
    out.paste(bottom, (30, 60 + top.height))
    return np.asarray(out)


def test_two_cards_with_the_same_music_are_two_pages_and_the_second_a_copy():
    one = framed(card())
    found = sheets.cut(sheet_of(one, one), sheet=2)
    assert [p.copy_of for p in found] == [None, 0]
    assert [p.sheet for p in found] == [2, 2]
    assert found[0].box[3] < found[1].box[1]


def test_two_cards_with_different_music_are_two_pages_and_no_copy():
    """Most of a card's ink is its frame and its staff lines: these two agree on
    more than 0.97 of it, and by that figure the second was left out."""
    found = sheets.cut(sheet_of(framed(card()), framed(card(notes=(0, 2), name="CYMBALS"))))
    assert [p.copy_of for p in found] == [None, None]


def test_a_card_that_differs_by_one_note_is_no_copy():
    one, other = card(), card()
    ImageDraw.Draw(other).ellipse([385, 154, 395, 162], fill=0)
    found = sheets.cut(sheet_of(framed(one), framed(other)))
    assert [p.copy_of for p in found] == [None, None]


def test_a_scanned_copy_with_specks_is_still_a_copy():
    one = framed(card())
    page = sheet_of(one, one).copy()
    page[np.random.default_rng(1).random(page.shape) < 0.002] = 90
    assert [p.copy_of for p in sheets.cut(page)] == [None, 0]


def test_cards_with_one_line_staves_are_cut_too():
    one = framed(card(lines=1, notes=(2,)))
    assert len(sheets.cut(sheet_of(one, one))) == 2


def test_two_systems_of_a_score_are_not_two_cards():
    """A system's first and last barline make a box with its outer staff
    lines, but the staff lines run to its sides."""
    system = card(staves=4, joined=True)
    draw = ImageDraw.Draw(system)
    draw.line([(850, 130), (850, 430)], fill=0, width=4)
    assert sheets.cut(sheet_of(system, system)) == [sheets.Printed(0)]


def test_a_sheet_with_one_frame_round_all_of_it_is_one_page():
    page = np.asarray(framed(card(width=1200, height=1600, staves=8)))
    assert sheets.cut(page) == [sheets.Printed(0)]


def test_a_card_beside_music_outside_any_frame_is_not_cut():
    one = framed(card())
    page = Image.fromarray(sheet_of(one, one)).copy()
    draw = ImageDraw.Draw(page)
    for k in range(5):
        draw.line([(40, 1500 + 8 * k), (1200, 1500 + 8 * k)], fill=0, width=2)
    assert sheets.cut(np.asarray(page)) == [sheets.Printed(0)]


def facing_pages(gap=60):
    left = card(width=900, height=1240, staves=8)
    right = card(width=900, height=1240, staves=9, notes=(0, 2), name="CYMBALS")
    out = Image.new("L", (1800 + gap, 1240), 255)
    out.paste(left, (0, 0))
    out.paste(right, (900 + gap, 0))
    return out


def test_two_facing_pages_on_one_sheet_are_cut_between_them():
    found = sheets.cut(np.asarray(facing_pages()))
    assert len(found) == 2
    assert found[0].box[2] == found[1].box[0] == pytest.approx(0.5, abs=0.03)


def test_the_shadow_of_a_spine_between_facing_pages_does_not_hide_the_cut():
    page = facing_pages()
    ImageDraw.Draw(page).rectangle([915, 0, 940, 1240], fill=120)
    assert len(sheets.cut(np.asarray(page))) == 2


def test_a_wide_page_of_music_is_one_page():
    page = draw_page(staves=6, space=10, width=1800, height=1200, top=150, left=80,
                     right_margin=80)
    assert sheets.cut(np.asarray(page)) == [sheets.Printed(0)]


def test_a_coda_set_apart_on_one_line_does_not_cut_a_wide_page():
    page = draw_page(staves=6, space=10, width=1800, height=1200, top=150, left=80,
                     right_margin=80)
    ImageDraw.Draw(page).rectangle([850, 1000, 950, 1100], fill=255)
    assert sheets.cut(np.asarray(page)) == [sheets.Printed(0)]


def test_the_printed_pages_are_written_with_only_their_own_words(tmp_path):
    import pymupdf

    sheet = pymupdf.open()
    page = sheet.new_page(width=600, height=800)
    page.insert_text((60, 100), "UPPER")
    page.insert_text((60, 500), "LOWER")
    page.draw_line((50, 120), (550, 120))
    page.draw_line((50, 520), (550, 520))
    sheet.save(tmp_path / "sheet.pdf")
    upper = sheets.Printed(0, (0.05, 0.05, 0.95, 0.45))
    lower = sheets.Printed(0, (0.05, 0.5, 0.95, 0.9))
    made = pymupdf.open(sheets.write(tmp_path / "sheet.pdf",
                                     [upper, lower, sheets.Printed(0)], tmp_path / "cut.pdf"))
    assert [p.get_text().split() for p in made] == [["UPPER"], ["LOWER"], ["UPPER", "LOWER"]]
    assert [len(p.get_drawings()) for p in made] == [1, 1, 2]
    assert made[1].rect.height == pytest.approx(320, abs=0.5)
    word = made[1].get_text("words")[0]
    assert word[0] == pytest.approx(60 - 30, abs=1)
    assert lower.on_sheet((0.0, 0.0, 1.0, 1.0)) == pytest.approx(lower.box)
