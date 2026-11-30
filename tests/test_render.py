"""Preparing a page for the engine: paper back to white without losing ink."""

import numpy as np
import pytest

from sheeets import render


def grey_page(paper=213, ink=55, grain=14.0, seed=3, shade=0.0):
    """A page of horizontal lines with a copier's greys and grain, optionally
    darker towards the right the way a photograph is."""
    rng = np.random.default_rng(seed)
    page = np.full((600, 800), float(paper))
    for y in range(100, 500, 20):
        page[y:y + 3, 60:740] = ink
    if shade:
        page *= np.linspace(1.0, 1.0 - shade, page.shape[1])[None, :]
    page += rng.normal(0.0, grain, page.shape)
    return np.clip(page, 0, 255).astype(np.uint8)


def test_the_levels_of_a_page_are_measured_not_assumed():
    ink, paper, grain = render.paper_and_ink(grey_page())
    # The median sits a little under the paper level, because some of the
    # page is ink: three grey levels on a page that is a seventh lines.
    assert abs(paper - 213) <= 4
    assert 10 <= grain <= 18
    assert ink < 80


def test_cleaning_puts_the_paper_back_to_white_and_keeps_the_lines():
    clean = render.cleaned(grey_page())
    between = clean[108:118, 100:700]   # paper between two lines
    on_line = clean[101, 100:700]       # the middle row of a line
    assert (between > 240).mean() > 0.98, "grain is still on the paper"
    assert on_line.mean() < 60, "the line was washed out with the grain"


def test_a_page_darker_on_one_side_is_evened_out():
    """One white point cannot serve a photograph: set for the bright side it
    leaves the dark side grey, set for the dark side it burns the ink off the
    bright side."""
    clean = render.cleaned(grey_page(grain=4.0, shade=0.35))
    left, right = clean[108:118, 100:200], clean[108:118, 600:700]
    assert left.mean() > 245 and right.mean() > 245
    assert clean[101, 600:700].mean() < 90


def test_a_page_that_is_already_clean_is_not_made_worse():
    page = np.full((400, 400), 255, dtype=np.uint8)
    page[100:103, 50:350] = 0
    clean = render.cleaned(page)
    assert clean[101, 60:340].max() < 40 and clean[150:300].min() > 240


def test_a_blank_page_is_left_alone():
    page = np.full((300, 300), 200, dtype=np.uint8)
    assert np.array_equal(render.cleaned(page), page)


def test_a_larger_reading_is_the_same_page_larger():
    page = grey_page()
    assert render.get("large")(page).shape == (750, 1000)


def test_a_size_can_be_asked_for_as_pixels_between_staff_lines():
    """x1.25 of a piano part and x1.25 of a nineteen-stave score are not the
    same reading.  What the engine responds to is how many pixels it has
    between two lines, so that is what `fit` asks for."""
    page = grey_page(grain=3.0)                      # lines every 20 px
    assert render.staff_space(page) == 20
    assert render.get("fit30")(page).shape == (900, 1200)
    assert render.get("fit20")(page) is page, "already that size: left alone"


def test_a_page_with_no_staves_is_not_resized_on_a_guess():
    page = np.full((300, 300), 255, dtype=np.uint8)
    assert render.get("fit30")(page) is page


def test_preparations_can_be_chained_by_name():
    assert render.get("clean-x0.5")(grey_page()).shape == (300, 400)


def test_an_unknown_rendering_is_refused_by_name():
    with pytest.raises(ValueError, match="plain"):
        render.get("sharpened")


def test_a_tilted_page_is_turned_flat_for_an_engine_that_does_not_deskew():
    """Copisteria has no deskew: on the roundtrip's small-print quartet,
    engraving turned 0.3 deg read 0.999 of notes, 0.6 deg 0.788 and 1.1 deg
    0.023, and the same pages turned flat first 0.999 on every input
    (2026-11-11)."""
    from make_fixture import draw_page

    from sheeets.detect.projection import ProjectionDetector

    tilted = np.asarray(draw_page(staves=6, space=11, skew_deg=1.1), dtype=np.uint8)
    flat = render.get("deskew")(tilted)
    assert flat.shape == tilted.shape
    assert abs(ProjectionDetector()._flatten(flat)[2]) < 0.15


def test_a_page_that_is_already_flat_is_left_alone():
    from make_fixture import draw_page

    page = np.asarray(draw_page(staves=6, space=11), dtype=np.uint8)
    assert render.get("deskew")(page) is page


def _one_line_page(**kwargs):
    from make_fixture import draw_page

    options = dict(staves=6, space=20, width=2480, height=3500, top=300, left=250,
                   joined=False, lines=1)
    options.update(kwargs)
    return np.asarray(draw_page(**options).convert("L"))


def test_four_lines_are_drawn_a_head_apart_round_each_one_line_staff():
    """The single line becomes the middle line of five, a head's height apart:
    on the engraved one-line snare parts Copisteria then read 618 of 664 notes
    it had read none of (NOTES.md, "Snare parts, tuplet numbers and rolls")."""
    from sheeets.detect.projection import ProjectionDetector
    from sheeets.model import PageImage

    page = _one_line_page()
    drawn = render.get("oneline")(page)
    found = ProjectionDetector().detect(PageImage(index=0, array=drawn, dpi=300))
    staves = found.staves
    assert len(staves) == 6
    gap = (3500 - 600 - 6 * 80) / 5
    for k, staff in enumerate(staves):
        assert abs(staff.lines[2] - (300 + k * (80 + gap) + 40)) <= 1.5
        assert abs(staff.space - 20) <= 2


def test_the_drawn_lines_run_as_far_as_the_line_they_are_drawn_round():
    page = _one_line_page(staves=2, height=1200)
    drawn = render.get("oneline")(page)
    added = (drawn < 128) & ~(page < 128)
    columns = np.flatnonzero(added.any(axis=0))
    assert abs(columns.min() - 250) <= 3 and abs(columns.max() - (2480 - 120)) <= 3


def test_a_page_with_no_one_line_staff_is_given_back_untouched():
    """Every page that is not a one-line page must read exactly as before:
    the same array, not a copy, so that nothing downstream can tell."""
    from make_fixture import draw_page

    page = np.asarray(draw_page(staves=6, space=20, width=2480, height=3500,
                                joined=False).convert("L"))
    assert render.get("oneline")(page) is page
    blank = np.full((400, 300), 255, dtype=np.uint8)
    assert render.get("oneline")(blank) is blank
