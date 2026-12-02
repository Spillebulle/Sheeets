"""The words above and below the staff, read off a picture.

The pages are drawn here: two staves and words over and under them in the
typeface Pillow carries.  Tesseract is real where a test needs it and is
skipped where it is not installed.
"""

import shutil

import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from sheeets import scan_text as st
from sheeets.scan_text import Found
from sheeets.staff_text import Printed

SPACE = 18
STAVES = [(300.0, 300.0 + 4 * SPACE), (700.0, 700.0 + 4 * SPACE)]
needs_tesseract = pytest.mark.skipif(not shutil.which("tesseract"),
                                     reason="tesseract not installed")


def _page(*texts, marks=(), blur=0.0, signs=()):
    """Two staves with each (words, x, foot) beside them, and each metronome
    mark (x, foot, number, filled) drawn as a note, an equals sign and a
    number."""
    image = Image.new("L", (1800, 1000), 255)
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(44)
    for top, _bottom in STAVES:
        for k in range(5):
            draw.line([(100, top + k * SPACE), (1700, top + k * SPACE)], fill=0, width=2)
    for words, x, foot in texts:
        draw.text((x, foot), words, font=font, fill=0, anchor="ls")
    for x, foot, number, filled in marks:
        draw.ellipse([x, foot - 13, x + 17, foot], fill=0 if filled else 255, outline=0, width=3)
        draw.line([(x + 16, foot - 6), (x + 16, foot - 42)], fill=0, width=3)
        for k in (8, 18):
            draw.line([(x + 32, foot - k), (x + 56, foot - k)], fill=0, width=3)
        draw.text((x + 70, foot), number, font=font, fill=0, anchor="ls")
    for box in signs:
        draw.ellipse(box, fill=0)
    if blur:
        image = image.filter(ImageFilter.GaussianBlur(blur))
    return np.asarray(image)


def _said(image, signs=()):
    return {f.printed.text: f for f in st.read(image, STAVES, signs)}


def _found(text, x, foot=100.0, sure=True, size=40.0):
    return Found(Printed(text, (x, foot - 0.95 * size, x + 0.5 * size * len(text),
                                foot + 0.2 * size), size), sure, [(text, 0.9)] * 2)


# ------------------------------------------------------------ the closed list


def test_a_line_is_known_only_if_every_word_of_it_is_one_printed_over_staves():
    assert st.known("Allegro con brio") and st.known("S.D. Snares off")
    assert st.known("To B. D.") and st.known("poco a poco accel.")
    assert not st.known("Allegro con bells and whistling")
    assert not st.known("Dark waters")


def test_what_tesseract_cannot_tell_apart_is_one_letter():
    """"rall." came back as "rail." in both readings on three pages of four."""
    assert st.known("rail.") and st.spelled("rail.") == "rall."


def test_piu_has_a_letter_tesseract_s_english_does_not():
    assert st.spelled("Poco pil mosso") == "Poco più mosso"
    assert not st.known("Pit")


def test_the_end_of_a_tempo_whose_start_was_not_read_is_not_known():
    """Off a hand-lettered part "Poco più mosso" came back as "MOSSo", both
    times the same."""
    assert st.known("più mosso") and st.known("a tempo")
    assert not st.known("MOSSo") and not st.known("tempo")


def test_a_line_that_goes_on_in_the_next_is_not_known():
    """"Suspended cymbal with" is the first line of "Suspended cymbal with
    side drum sticks"."""
    assert not st.known("Suspended cymbal with")
    assert st.known("Snares off")


def test_an_instrument_s_number_is_part_of_its_name():
    """Seven of "tom 2" and "tom 3" off a photocopy were written as "tom"."""
    assert st.spelled("tom 2") == "tom 2" and st.known("Perc. 1")
    assert not st.known("2 tom") and not st.known("rit. 2")


def test_small_words_that_join_others_say_nothing_alone():
    assert not st.known("on") and not st.known("poco") and not st.known("2")


def test_a_word_s_odd_capitals_are_a_misreading_and_its_stops_are_one():
    assert st.spelled("TomS") == "Toms" and st.spelled("Glock..") == "Glock."
    assert st.spelled("PERCUSSION") == "PERCUSSION"


# ----------------------------------------------------- what is one line of words


def test_two_tempos_set_level_and_close_are_two_texts():
    assert len(st._joined([_found("Vivace", 100), _found("Vivo", 245)])) == 2


def test_an_instrument_in_two_words_set_wide_is_one_text():
    """"Susp." and "Cym." were written as two instruments."""
    (one,) = st._joined([_found("Susp.", 100), _found("Cym.", 250)])
    assert one.printed.text == "Susp. Cym." and one.sure


def test_a_line_that_begins_with_con_began_in_the_one_before_it():
    (one,) = st._joined([_found("Allegro", 100), _found("con fuoco.", 260)])
    assert one.printed.text == "Allegro con fuoco."
    (one,) = st._joined([_found("tamb.", 100), _found("on h/h", 220)])
    assert one.printed.text == "tamb. on h/h"
    assert len(st._joined([_found("Allegro", 100), _found("on the rim", 260)])) == 2


def test_two_words_whose_letters_do_not_say_the_same_line_are_joined_by_what_they_say():
    """"snares" is all small letters and an italic "off" goes under the line:
    half the size of each other, and 10 px apart."""
    (one,) = st._joined([_found("snares", 100, 395, size=30.0),
                         _found("off", 205, 405, sure=False, size=60.0)])
    assert one.printed.text == "snares off" and one.sure


def test_a_sure_start_and_an_unsure_end_are_one_text_that_is_not_sure():
    """What is written of a line is all of it or none."""
    (one,) = st._joined([_found("China cym.", 100), _found("if pxss.", 320, sure=False)])
    assert one.printed.text == "China cym. if pxss." and not one.sure


def test_a_sure_line_set_against_one_that_was_not_read_is_half_a_text():
    """A hand-lettered "molto" over "rall." came back as "lto" and "rall."."""
    over, under = _found("lto", 100, 100, sure=False), _found("rall.", 100, 140)
    st._whole([over, under])
    assert not under.sure and "over or under" in under.why
    far = _found("rall.", 100, 240)
    st._whole([over, far])
    assert far.sure
    first, beside = _found("Sus.", 100), _found("CdM", 190, 112, sure=False)
    st._whole([first, beside])
    assert not first.sure and "beside" in first.why


def test_two_readings_that_differ_need_a_third_and_none_against_them():
    assert st._vote([("Glock.", 0.9), ("Glock.", 0.8)]) == "Glock."
    assert st._vote([("Glock.", 0.9), ("Glxck.", 0.8)]) is None
    assert st._vote([("Glock.", 0.9), ("Glxck.", 0.8), ("Glock", 0.7)]) == "Glock."
    assert st._vote([("solo", 0.9), ("soli", 0.8), ("solo", 0.9)]) is None


def test_scraps_of_music_read_as_letters_are_not_offered_and_words_are():
    def offered(text, sure):
        return st.worth_offering(Found(Printed(text, (0, 0, 1, 1), 10.0), False,
                                       [(text, sure)] * 2, "", True))

    assert offered("like a distant bell", 0.8)
    assert not offered("ti", 0.9) and not offered("RLRR", 0.9) and not offered("JJ7 a b", 0.2)


# ------------------------------------------------------------------ off a page


@needs_tesseract
@pytest.mark.parametrize("blur", [0.0, 1.2])
def test_words_over_and_under_a_staff_are_read_and_known_words_are_sure(blur):
    found = _said(_page(("Allegro con brio", 200, 270), ("simile", 900, 430),
                        ("Dark waters", 300, 660), blur=blur))
    assert found["Allegro con brio"].sure and found["simile"].sure
    assert not found["Dark waters"].sure                   # offered, not written
    x0, y0, x1, y1 = found["simile"].printed.box
    assert abs(x0 - 900) < 8 and 380 < y0 < 405 and 428 <= y1 < 445


@needs_tesseract
def test_a_metronome_mark_is_a_note_an_equals_sign_and_a_number():
    found = _said(_page(marks=[(300, 270, "96", True), (900, 270, "60", False)]))
    marks = {f.printed.unit: f for f in found.values()}
    assert marks["quarter"].printed.text.endswith("= 96") and marks["quarter"].sure
    assert marks["half"].printed.text.endswith("= 60") and marks["half"].sure


@needs_tesseract
def test_the_dot_of_a_dotted_note_is_seen_through_the_grain_of_a_photocopy():
    """Four of eight were lost, and the mark written without them, where a
    speck stood between the dot and the sign."""
    page = _page(marks=[(300, 270, "96", True)]).copy()
    page[258:265, 322:329] = 0
    grain = np.random.default_rng(3).normal(215, 12, page.shape)
    page = np.clip(np.where(page < 128, page + 45.0, grain), 0, 255).astype(np.uint8)
    (mark,) = [f for f in _said(page).values() if f.printed.unit]
    assert mark.printed.dotted and mark.sure


@needs_tesseract
def test_an_eighth_is_told_by_a_flag_that_stands_clear_of_its_stem():
    page = _page(marks=[(300, 270, "96", True)]).copy()
    for k in range(30):                        # from the top of the stem, outwards and down
        x = 318 + round(8 * min(1.0, k / 10))
        page[230 + k, x:x + 3] = 0
    (mark,) = [f for f in _said(page).values() if f.printed.unit]
    assert (mark.printed.unit, mark.printed.dotted) == ("eighth", False)


def test_a_word_midway_between_two_staves_is_never_sure_of_its_staff():
    """3.0 spaces under one and 3.1 over the next: written five bars off."""
    from sheeets import staff_text

    mid = Printed("Snare Drum", (300, 528, 500, 548), 20.0, scanned=True, plain_words=True)
    staff_text.place([mid], STAVES, [])
    near = Printed("Snare Drum", (300, 390, 500, 410), 20.0, scanned=True, plain_words=True)
    staff_text.place([near], STAVES, [])
    assert mid.unsure and not near.unsure


def test_a_line_with_an_unread_letter_beside_it_is_not_sure():
    line = _found("poco cresc.", 100, 100)
    st._whole([line], [st.Piece(80, 82, 95, 100, (1,))])
    assert not line.sure


@needs_tesseract
def test_a_number_without_a_note_before_its_equals_sign_is_never_sure():
    found = _said(_page(("= 96", 600, 270)))
    assert found and not any(f.sure for f in found.values())


@needs_tesseract
def test_a_sign_the_first_engine_boxed_is_not_read_as_a_letter():
    box = [520, 238, 548, 270]
    page = _page(("solo", 400, 270), signs=[box])
    assert "solo" in _said(page, [box])


@needs_tesseract
def test_a_page_of_staves_and_nothing_else_has_no_words():
    assert _said(_page()) == {}


def test_without_tesseract_a_page_has_no_words(monkeypatch):
    monkeypatch.setattr(st.shutil, "which", lambda _name: None)
    assert st.read(_page(("solo", 400, 270)), STAVES, []) == []


def test_the_holes_in_a_number_s_figures_have_to_be_the_number_s():
    """Print blurred over reads "90" as "20" at three sizes of five; a 9 and
    an 0 have a hole each and a 2 has none."""
    ink = st.ink_of(_page(("90", 400, 270)), STAVES, [])
    pieces = [p for p in ink.pieces if 390 < p.x0 < 480]
    assert st.holes_agree(ink, pieces, "90")
    assert not st.holes_agree(ink, pieces, "20")


def test_a_staff_only_the_first_engine_saw_is_a_staff():
    """From its boxes round the bars: a phone's picture of small print lost 14
    staves of 56, and the words beside one went to the next."""
    def bar(x, top, bottom, conf=0.9):
        return {"cls": "measure", "conf": conf, "xyxy": [x, top, x + 200, bottom]}

    seen = [bar(100, 301, 373), bar(300, 299, 371), bar(100, 500, 571), bar(300, 501, 573),
            bar(100, 900, 905), bar(100, 600, 672, 0.1)]
    assert st.all_staves([(300, 372), (700, 772)], seen) == [(300, 372), (500.5, 572.0), (700, 772)]


def test_a_title_front_matter_took_is_not_read_again():
    front = {"fields": {"title": {"page": 1, "box": [0.1, 0.05, 0.5, 0.1]}},
             "others": [{"page": 2, "box": [0, 0, 1, 1]}]}
    assert st._front_boxes(front, 1, (1000, 2000)) == [(200.0, 50.0, 1000.0, 100.0)]
