"""Which line at the head of a page is which, and where a movement starts.

The lines are given here as tesseract returned them on the engraved
benchmark (`tools/frontmatter.py`), with their boxes; no OCR runs except in
the two tests that draw words and read them back, which are skipped without
`tesseract`.
"""

import shutil
from types import SimpleNamespace

import numpy as np
import pytest

from sheeets import front_read as fr
from sheeets.front_read import Line, Reading

W, H, SPACE = 2480, 3508, 20.0
LEFT, RIGHT = 120, 2360


def page(tops, index=0, indents=()):
    """A detected page: one staff a system at these tops, some set in."""
    systems = []
    for k, top in enumerate(tops):
        staff = SimpleNamespace(top=float(top), bottom=float(top + 4 * SPACE),
                                x0=LEFT + (180 if k in indents else 0), x1=RIGHT, space=SPACE)
        systems.append(SimpleNamespace(staves=[staff]))
    return SimpleNamespace(page=SimpleNamespace(index=index), image=np.zeros((H, W), np.uint8),
                           systems=systems, space=SPACE)


def line(text, x0, y0, x1, y1, region="head", system=0, confidence=0.92, page=1):
    return Line(text, confidence, (x0, y0, x1, y1), page, region, system, height=float(y1 - y0))


def centred(text, y0, tall, wide=600, **more):
    middle = (LEFT + RIGHT) // 2
    return line(text, middle - wide // 2, y0, middle + wide // 2, y0 + tall, **more)


def read(lines, tops=(600, 900, 1200, 1500), first=True, indents=(), index=0):
    reading = Reading()
    fr.classify(lines, page(tops, index, indents), first, reading)
    return reading


def roles(reading):
    return {(i.role, i.text, i.sure) for i in reading.items}


HEAD = [
    line("Clarinet in Bb 1", 135, 94, 538, 132),
    line("Edvard Solheim", 2026, 97, 2361, 132),
    centred("Nocturne", 165, 80),
    centred("for brass band", 270, 40, wide=380),
    line("Transcribed by J. P. Whitcombe", 1692, 315, 2361, 358),
    line("Allegretto", 384, 540, 622, 579),
]


def test_position_and_size_say_what_each_line_of_a_title_page_is():
    found = read(HEAD)
    assert roles(found) == {
        ("title", "Nocturne", True), ("subtitle", "for brass band", True),
        ("composer", "Edvard Solheim", True), ("part", "Clarinet in Bb 1", True),
        ("arranger", "Transcribed by J. P. Whitcombe", True), ("tempo", "Allegretto", True)}
    arranger = next(i for i in found.items if i.role == "arranger")
    assert arranger.name == "J. P. Whitcombe"
    assert found.movements == []


def test_a_box_is_kept_as_fractions_of_the_page():
    title = read(HEAD).best("title")
    assert title.box == (round(940 / W, 4), round(165 / H, 4), round(1540 / W, 4), round(245 / H, 4))
    assert title.page == 1 and title.source == "ocr"


def test_words_not_read_cleanly_are_offered_not_written():
    """`SURE`: on the engraved benchmark every line tesseract was under 0.80
    sure of that was graded was misread; see NOTES.md, "Front matter"."""
    found = read([centred("Song Wi'tho_ut Words", 165, 80, confidence=0.55),
                  line("Anton Ruzicka", 2026, 300, 2361, 340, confidence=0.91)])
    assert found.best("title") is None and found.offered("title").text == "Song Wi'tho_ut Words"
    assert found.best("composer").text == "Anton Ruzicka"


def test_the_words_on_a_line_say_what_it_is_wherever_it_stands():
    found = read([centred("Aubade", 165, 80),
                  line("Words by Clara Lindqvist", 135, 300, 700, 340),
                  line("Music by Louis Carpentier", 135, 350, 720, 390),
                  line("arr.: Thomas Arkwright", 1800, 300, 2361, 340),
                  centred("Copyright 1987 by Northfield Music Press. All Rights Reserved.",
                          3300, 34, wide=1400, region="foot", system=None)])
    named = {i.role: (i.text, i.name) for i in found.items}
    assert named["lyricist"] == ("Words by Clara Lindqvist", "Clara Lindqvist")
    assert named["composer"] == ("Music by Louis Carpentier", "Louis Carpentier")
    assert named["arranger"] == ("arr.: Thomas Arkwright", "Thomas Arkwright")
    assert named["rights"][0].startswith("Copyright 1987")


def test_a_subtitle_that_names_an_ensemble_is_not_the_part():
    found = read([centred("Intrada", 165, 80),
                  centred("for wind ensemble and percussion", 270, 40),
                  line("Percussion 1", 135, 94, 420, 132)])
    assert found.best("subtitle").text == "for wind ensemble and percussion"
    assert found.best("part").text == "Percussion 1"


@pytest.mark.parametrize("words, known", [
    ("Timpani in F, C", "timpani"), ("2nd Horn in F", "horn"), ("Solo Cornet", "cornet"),
    ("Glockenspel", "glockenspiel"),          # a letter dropped by the reader
    ("for brass band", None), ("Concerto for Horn", None), ("Three Northern Dances", None),
    ("Edvard Solheim", None),
])
def test_a_part_s_name_is_one_that_holds_a_known_instrument(words, known):
    assert fr.instrument_in(words) == known


@pytest.mark.parametrize("words, yes", [
    ("Allegro con brio", True), ("Tempo di marcia", True), ("Andante cantabile", True),
    ("Allegret'to", True), ("Violin II", False), ("Nocturne", False), ("mf", False),
])
def test_a_tempo_is_one_whose_first_word_is_a_tempo_word(words, yes):
    assert fr.tempo_in(words) is yes


def test_a_name_under_the_composer_with_no_word_saying_what_it_is_is_offered_as_nothing():
    found = read([centred("Elegy", 165, 80), line("Helen M. Byrne", 2026, 97, 2361, 132),
                  line("Peter van Dalen", 2010, 150, 2361, 185)])
    assert found.best("composer").text == "Helen M. Byrne"
    other = found.offered("other")
    assert other.text == "Peter van Dalen" and "no word saying what it is" in other.why
    assert found.best("arranger") is None


def test_a_kind_of_piece_at_the_right_margin_is_not_the_composer():
    """A real march card: "QUICK MARCH" over "T. J. HARLOW", both at the
    right margin.  The first line there was written as the composer."""
    found = read([centred("CASTLE GATE", 165, 60),
                  line("QUICK MARCH", 2000, 150, 2361, 185),
                  line("T. J. HARLOW", 2040, 200, 2361, 235)])
    assert found.best("composer").text == "T. J. HARLOW"
    assert found.offered("other").why == "what kind of piece it is"


def test_a_name_with_a_mark_standing_alone_in_it_was_misread_and_is_offered():
    found = read([centred("CASTLE GATE", 165, 60),
                  line("T. ). HARLOW", 2040, 200, 2361, 235, confidence=0.91)])
    assert found.best("composer") is None
    assert found.offered("composer").why == "it does not read as a name"


@pytest.mark.parametrize("words, yes", [
    ("QUICK MARCH", True), ("Concert Waltz", True), ("Hymn Tune", True),
    ("for brass band", False), ("Edvard Solheim", False), ("March of the Lanterns", False),
])
def test_a_kind_of_piece_is_a_line_of_nothing_but_words_for_one(words, yes):
    assert fr.genre_in(words) is yes


def test_two_lines_as_large_as_each_other_are_two_candidates_for_the_title():
    found = read([centred("CASTLE ON THE HILL", 120, 80), centred("FESTIVE OVERTURE", 400, 78)])
    assert found.best("title") is None
    assert found.offered("title").text == "CASTLE ON THE HILL"
    assert "'FESTIVE OVERTURE'" in found.offered("title").why
    assert found.offered("other").text == "FESTIVE OVERTURE"


def test_a_title_set_on_two_lines_is_one_title():
    found = read([centred("Variations on", 120, 80), centred("a Folk Tune", 215, 78)])
    assert found.best("title").text == "Variations on a Folk Tune"


def test_numbered_headings_start_movements_and_the_first_is_not_a_boundary():
    lines = [centred("Suite", 100, 80), line("Timpani", 135, 94, 330, 132),
             centred("1. Prelude", 500, 40, wide=300),
             centred("2. Air", 1080, 40, wide=200, region="gap", system=2),
             line("Moderato", 130, 1140, 360, 1175, region="gap", system=2)]
    found = read(lines)
    assert [(m.system, m.number, m.title, m.first, m.sure) for m in found.movements] == [
        (0, "1", "1. Prelude", True, True), (2, "2", "2. Air", False, True)]
    assert found.movements[1].tempo == "Moderato"
    assert found.best("subtitle") is None       # the first heading is not the subtitle


@pytest.mark.parametrize("words", ["1.", "2.", "18.", "1. Opt. Repeat", "1. Pl. Marimba", "I"])
def test_an_ending_a_player_s_number_or_a_page_s_is_no_movement(words):
    """Four such starts were written into pieces and five asked about."""
    found = read([centred("Elegy", 165, 80), centred(words, 1120, 30, wide=160, region="gap", system=2)])
    assert found.movements == []


def test_a_number_alone_is_a_movement_s_where_the_page_is_laid_out_for_one():
    found = read([centred("Elegy", 165, 80), centred("2.", 1280, 40, wide=60, region="gap", system=2)],
                 tops=(600, 900, 1400, 1700, 2000), indents=(2,))
    assert [(m.system, m.number) for m in found.movements] == [(2, "2")]


def test_a_tempo_over_a_system_that_starts_nothing_is_left_to_the_engines():
    found = read([centred("Elegy", 165, 80),
                  line("Allegro", 130, 840, 300, 875, region="gap", system=1)])
    assert not [i for i in found.items if i.role == "tempo"]


def test_an_unnumbered_heading_needs_the_layout_to_agree():
    """A line of words between two systems is most often not a heading."""
    alone = read([centred("Elegy", 165, 80),
                  centred("Chorale", 1100, 40, wide=220, region="gap", system=2)],
                 tops=(600, 900, 1200, 1500))
    assert alone.movements == []
    wide = read([centred("Elegy", 165, 80),
                 centred("Chorale", 1280, 40, wide=220, region="gap", system=2)],
                tops=(600, 900, 1400, 1700, 2000), indents=(2,))
    assert [(m.system, m.title, m.sure) for m in wide.movements] == [(2, "Chorale", True)]
    assert wide.movements[0].cues == ["a heading", "the system is set in from the margin",
                                      "a wider gap above it"]


def test_a_system_set_in_under_a_wide_gap_with_no_words_is_offered_as_a_start():
    found = read([centred("Elegy", 165, 80)], tops=(600, 900, 1400, 1700, 2000), indents=(2,))
    assert [(m.system, m.title, m.sure) for m in found.movements] == [(2, "", False)]


def test_a_later_page_s_running_header_is_not_a_movement_and_its_part_name_is_kept():
    found = Reading()
    fr.classify(HEAD, page((600, 900, 1200)), True, found)
    fr.classify([line("Nocturne", 135, 90, 420, 125, page=2),
                 line("Clarinet in Bb 1", 1960, 90, 2361, 125, page=2),
                 centred("- 2 -", 90, 30, wide=80, page=2)],
                page((400, 700, 1000), index=1), False, found)
    assert found.movements == []
    assert [p.part for p in found.pages] == ["Clarinet in Bb 1", "Clarinet in Bb 1"]
    fr._book(found)
    assert found.warnings == []


def test_a_numbered_heading_at_the_top_of_a_later_page_starts_a_movement_there():
    found = Reading()
    fr.classify([centred("A Winter's Tale", 80, 70)], page((900, 1900)), True, found)
    fr.classify([centred("II. Noon", 195, 40, wide=220, page=2)],
                page((680, 1700), index=1), False, found)
    assert [(m.page, m.system, m.title, m.sure) for m in found.movements] == [
        (2, 0, "II. Noon", True)]


def test_pages_headed_with_different_parts_are_a_book_of_parts():
    found = Reading()
    fr.classify([centred("Rule", 100, 80), line("Solo Cornet", 135, 94, 420, 132)],
                page((600, 900)), True, found)
    fr.classify([line("Horn 1", 135, 94, 330, 132, page=2)], page((600, 900), index=1),
                False, found)
    fr._book(found)
    assert found.warnings == ["page 2 is headed 'Horn 1' where page 1 is headed 'Solo Cornet': "
                              "this file may hold more than one part"]


def test_noise_read_off_a_slur_is_not_a_line_of_words():
    found = read([centred("Elegy", 165, 80), line("4dD-", 1008, 520, 1090, 548, confidence=0.2),
                  line("~~", 300, 500, 380, 530, confidence=0.6)])
    assert roles(found) == {("title", "Elegy", True)}


# ------------------------------------------------------- lines on a real image


def drawn(words, tall=44, frame=False):
    """A strip of white page with words drawn on it, as an array.

    In the font Pillow carries, not one by name: these tests asked for
    arial.ttf and were skipped in the Docker image, which has none."""
    from PIL import Image, ImageDraw, ImageFont

    font = ImageFont.load_default(tall)
    image = Image.new("L", (1400, 300), 255)
    pen = ImageDraw.Draw(image)
    pen.text((200, 120), words, font=font, fill=0)
    if frame:
        x0, y0, x1, y1 = pen.textbbox((200, 120), words, font=font)
        pen.rectangle((x0 - 9, y0 - 9, x1 + 9, y1 + 9), outline=0, width=3)
    return np.asarray(image)


def test_words_are_gathered_into_one_line_and_a_frame_round_them_is_left_out():
    image = drawn("Percussion 1", frame=True)
    found = fr.find_lines(image, 0, 300, SPACE)
    assert len(found) == 1 and found[0][1] is True and 20 <= found[0][2] <= 40
    x0, y0, x1, y1 = found[0][0]
    assert 190 <= x0 <= 210 and 440 <= x1 <= 520 and 28 <= y1 - y0 <= 50


def test_two_lines_set_close_enough_to_touch_are_two_lines():
    from PIL import Image, ImageDraw, ImageFont

    font = ImageFont.load_default(40)
    image = Image.new("L", (1400, 300), 255)
    pen = ImageDraw.Draw(image)
    pen.text((300, 100), "Three Northern Dances", font=font, fill=0)
    pen.text((380, 146), "for young players", font=font, fill=0)
    found = fr.find_lines(np.asarray(image), 0, 300, SPACE)
    assert len(found) == 2


def test_display_type_let_out_wide_is_one_line_and_words_of_two_sizes_are_two():
    from PIL import Image, ImageDraw, ImageFont

    big, small = ImageFont.load_default(48), ImageFont.load_default(30)
    image = Image.new("L", (1800, 300), 255)
    pen = ImageDraw.Draw(image)
    pen.text((300, 100), "CASTLES", font=big, fill=0)
    pen.text((566, 100), "GATE", font=big, fill=0)             # two letters' height apart
    pen.text((740, 112), "QUICK MARCH", font=small, fill=0)    # nearer, and smaller
    found = fr.find_lines(np.asarray(image), 0, 300, SPACE)
    assert len(found) == 2
    assert found[0][0][0] < 320 and 680 < found[0][0][2] < 700


@pytest.mark.skipif(shutil.which("tesseract") is None, reason="needs tesseract")
def test_a_line_is_read_with_how_sure_the_reader_was():
    image = drawn("Transcribed by J. P. Whitcombe")
    (box, framed, _core), = fr.find_lines(image, 0, 300, SPACE)
    words, sure = fr.ocr_line(fr._crop(image, box, framed))
    assert words == "Transcribed by J. P. Whitcombe" and sure > 0.8


@pytest.mark.skipif(shutil.which("tesseract") is None, reason="needs tesseract")
def test_a_name_in_a_frame_is_read_without_its_frame():
    image = drawn("Percussion 1", frame=True)
    (box, framed, _core), = fr.find_lines(image, 0, 300, SPACE)
    words, _sure = fr.ocr_line(fr._crop(image, box, framed))
    assert words == "Percussion 1"


# ---- a born-digital part, as its own text came out of the file -------------
# Every rule below was written after reading one real part's PDF beside what
# the reader made of it; the words here are invented, the layout is its.

def pdf(text, x0, y0, x1, y1, **more):
    made = line(text, x0, y0, x1, y1, confidence=1.0, **more)
    made.source = "pdf-text"
    return made


class _Sheet:
    rect = SimpleNamespace(width=595.0, height=842.0)
    rotation = 0

    def __init__(self, spans):
        self.spans = spans

    def get_image_info(self):
        return []

    def get_text(self, _how):
        return {"blocks": [{"lines": [{"spans": self.spans}]}]}


def _span(text, x0, x1, size=9.0, font="ArialMT", y=70.0):
    return {"text": text, "bbox": (x0, y, x1, y + size), "size": size, "font": font}


def test_words_a_file_carries_one_by_one_are_a_line_with_spaces_in_it():
    """Measured: 'AntonRuzicka(2016)', and '1.Dawn.' not known for a heading."""
    source = SimpleNamespace(_doc=[_Sheet([_span("Anton", 461, 488), _span("Ruzicka", 491, 524),
                                           _span("(2016)", 527, 553),
                                           _span("far away", 100, 140)])])
    found = fr._pdf_lines(source, 0, 72.0, 1)
    assert [l.text for l in found] == ["far away", "Anton Ruzicka (2016)"]


def test_a_title_drawn_twice_for_its_shadow_is_one_line():
    source = SimpleNamespace(_doc=[_Sheet([_span("Nocturne", 149, 445, 53.0),
                                           _span("Nocturne", 147, 443, 53.0)])])
    assert len(fr._pdf_lines(source, 0, 72.0, 1)) == 1


def test_letters_a_file_cannot_spell_are_not_words_it_can_be_trusted_for():
    assert fr._unspelled("Noct\ue006\ue003ne") and not fr._unspelled("Nocturne")
    art = pdf("Noctne", 620, 143, 1856, 365)
    art.unspelled, art.source, art.confidence = True, "ocr", 0.0
    art.height = 110.0
    heading = pdf("1. Dawn", 1086, 366, 1392, 447)
    heading.height = 36.0
    found = read([art, heading])
    # the display line keeps its place: the heading under it is not the title
    assert found.best("title") is None and found.offered("title").text == "Noctne"
    assert found.movements[0].title == "1. Dawn" and found.movements[0].first


def test_instruments_listed_under_each_other_are_one_part_name():
    stack = [pdf(name, 178, 59 + 45 * n, 178 + 30 * len(name), 102 + 45 * n)
             for n, name in enumerate(["Glockenspiel", "Tam-tam", "Bass Drum", "Temple Blocks"])]
    found = read([centred("Nocturne", 165, 80), *stack,
                  pdf("medium hard mallets.", 301, 510, 551, 539)])
    assert found.best("part").text == "Glockenspiel, Tam-tam, Bass Drum, Temple Blocks"
    assert [i.role for i in found.items] == ["title", "part"]


def test_a_part_with_its_number_is_the_name_whatever_instruments_stand_by_it():
    listed = pdf("Glockenspiel, Bass Drum", 178, 300, 560, 335)
    found = read([centred("Nocturne", 165, 80), pdf("Percussion 1", 178, 59, 400, 102), listed])
    assert found.best("part").text == "Percussion 1"
    found = read([centred("Nocturne", 165, 80), pdf("Percussion 1", 178, 59, 400, 102),
                  pdf("Percussion 2", 178, 300, 400, 335)])
    assert found.best("part") is None                  # two names: which is not known


def test_a_list_of_instruments_on_one_line_names_a_part_and_a_key_does_not_stop_one():
    assert fr.instrument_in("Glockenspiel, Percussion, Tam-tam, Tambourine, Bass Drum")
    assert fr.instrument_in("Timpani in F, C") == "timpani"


def test_a_tempo_of_three_lines_is_one_marking_and_its_first_line_is_the_tempo():
    found = read([centred("Nocturne", 165, 80),
                  pdf("how to play. softly", 301, 550, 551, 579),
                  pdf("Grave", 238, 387, 324, 421), pdf("c. = 34 (in 8)", 238, 425, 435, 460),
                  pdf("Like a hymn/far off.", 238, 464, 612, 499),
                  pdf("accel.", 1499, 490, 1582, 524), pdf("Soli. Innocently", 1505, 530, 1684, 559)])
    assert roles(found) == {("title", "Nocturne", True), ("tempo", "Grave", True)}


def test_how_to_play_is_not_how_fast():
    found = read([centred("Nocturne", 165, 80), pdf("medium hard mallets.", 301, 510, 551, 539)])
    assert roles(found) == {("title", "Nocturne", True)}


def test_a_line_in_the_middle_third_but_not_under_the_title_is_not_the_subtitle():
    found = read([centred("Nocturne", 165, 80), pdf("To Perc.", 1420, 300, 1560, 335)])
    assert found.best("subtitle") is None


def test_words_guessed_at_with_nothing_to_say_what_they_are_are_left_out():
    """Pencil and a slur's end, read at 0.38 and 0.58 on real parts and
    offered as subtitles."""
    found = read([centred("Nocturne", 165, 80), centred("-Tim' +fL", 270, 40, confidence=0.58),
                  line("S.N Snaree nff", 135, 300, 500, 340, confidence=0.42)])
    assert roles(found) == {("title", "Nocturne", True)}


def test_rehearsal_letters_are_not_movements():
    """A part lettered A to X: "I", "V" and "X" came back as three movements."""
    reading = Reading()
    first = [centred("Nocturne", 165, 80), pdf("1. Dawn", 1086, 366, 1392, 447),
             pdf("E", 605, 821, 628, 864, region="gap", system=1),
             pdf("F", 605, 1121, 628, 1164, region="gap", system=2)]
    fr.classify(first, page((600, 900, 1200, 1500)), True, reading)
    later = [pdf("I", 230, 421, 240, 464, region="gap", system=1),
             pdf("2. Dusk", 1086, 1050, 1392, 1130, region="gap", system=2),
             pdf("V", 230, 1421, 240, 1464, region="gap", system=3)]
    fr.classify(later, page((600, 900, 1200, 1500), index=1), False, reading)
    fr._in_order(reading)
    assert [m.title for m in reading.movements] == ["1. Dawn", "2. Dusk"]


def test_a_numeral_out_of_turn_where_the_layout_starts_a_movement_is_kept_as_an_offer():
    """On a scan the numeral before it may be the one that was not read: the
    engraved photocopies lost "III" with "II" when the rule dropped both."""
    reading = Reading()
    fr.classify([centred("Nocturne", 165, 80), centred("I", 480, 40, wide=30)],
                page((600, 900, 1200, 1500)), True, reading)
    fr.classify([centred("III", 1380, 40, wide=60, region="gap", system=3, page=2)],
                page((600, 800, 1000, 1500), index=1, indents=(3,)), False, reading)
    fr._in_order(reading)
    assert [(m.number, m.sure) for m in reading.movements] == [("I", True), ("III", False)]


def test_a_numbered_heading_out_of_turn_is_offered_and_says_why():
    reading = Reading()
    fr.classify([centred("Nocturne", 165, 80), pdf("1. Dawn", 1086, 366, 1392, 447),
                 pdf("4. Night", 1086, 1050, 1392, 1130, region="gap", system=2)],
                page((600, 900, 1200, 1500)), True, reading)
    fr._in_order(reading)
    assert [(m.title, m.sure) for m in reading.movements] == [("1. Dawn", True), ("4. Night", False)]
    assert "its number does not follow the one before" in reading.movements[1].cues


@pytest.mark.parametrize("number, count", [("2", 2), ("No. 3", 3), ("IV", 4), ("IX", 9),
                                           ("III", 3), ("A", None)])
def test_a_movement_number_is_a_count(number, count):
    assert fr._count(number) == count


def test_words_in_brackets_over_a_system_set_in_are_not_a_movement():
    found = read([pdf("(drum kit + tamb.)", 610, 1010, 850, 1045, region="gap", system=2)],
                 tops=(600, 800, 1200, 1400, 1600), first=False, indents=(2,), index=1)
    assert all(not m.title for m in found.movements)


def test_a_gap_wide_enough_to_hold_staves_nobody_found_is_not_a_cue():
    found = read([], tops=(600, 800, 1000, 2400, 2600), first=False, indents=(3,), index=1)
    assert found.movements == []


def test_an_instrument_printed_on_the_staff_is_not_the_page_s_header():
    """"Percussion" over the first bar of a page is a change of instrument;
    two such made a book of parts out of one player's."""
    found = read([pdf("Percussion", 610, 530, 760, 565),
                  pdf("Glockenspiel, Tam-tam", 1000, 102, 1500, 140)],
                 first=False, index=1)
    assert found.pages[0].part == "Glockenspiel, Tam-tam"


def test_a_known_instrument_read_as_a_guess_is_offered_not_dropped():
    """"'PERCUSSION" on a grey photocopy, at 0.12: ask which of a list it is."""
    found = read([centred("JUBILEE MARCH", 165, 60),
                  line("'PERCUSSION", 135, 170, 420, 206, confidence=0.12),
                  line("ottt (I e g S", 1643, 215, 1867, 240, confidence=0.12)])
    assert found.best("part") is None and found.offered("part").text == "'PERCUSSION"
    assert len(found.items) == 2


def test_a_stroke_as_thin_as_a_one_belongs_to_the_line_it_ends():
    """A real part: "Percussion 1" written as "Percussion"."""
    image = np.full((300, 1200), 255, np.uint8)
    for n in range(8):                                  # eight letters, blocks
        image[110:140, 200 + 34 * n:226 + 34 * n] = 0
    image[108:140, 490:494] = 0                         # the figure 1
    (box, _framed, _core), = fr.find_lines(image, 0, 300, SPACE)
    assert box[2] >= 494
    image[108:140, 490:494] = 255
    image[108:140, 900:904] = 0                         # a stroke alone is no line
    (box, _framed, _core), = fr.find_lines(image, 0, 300, SPACE)
    assert box[2] < 500


def test_a_book_shows_itself_even_where_its_first_page_s_name_was_not_made_out():
    """A real book of parts: page 1's "Cornet in Bb" was as large as the title
    and named nothing; pages 2 to 5 were headed with three parts' names."""
    reading = Reading()
    for index, name in enumerate(["", "Cornet in B", "Cornet 1n Bt", "Soprano"]):
        lines = [line(name, 135, 94, 538, 132, page=index + 1)] if name else []
        fr.classify(lines, page((600, 900), index=index), False, reading)
    fr._book(reading)
    assert len(reading.warnings) == 1 and "page 4 is headed 'Soprano'" in reading.warnings[0]


def test_a_copyright_block_of_three_lines_is_one_line_of_rights():
    foot = dict(region="foot", system=None)
    found = read([centred("Nocturne", 165, 80),
                  centred("© 1989 Northfield Music Press", 3300, 34, wide=900, **foot),
                  centred("64 Mill End, Northfield", 3340, 34, wide=800, **foot),
                  centred("All Rights Reserved  Printed in England", 3380, 34, wide=1000, **foot),
                  line("NM - 1. plass", 2000, 3300, 2300, 3334, **foot)])
    assert found.best("rights").text == ("© 1989 Northfield Music Press 64 Mill End, Northfield "
                                         "All Rights Reserved  Printed in England")


def test_a_title_that_opens_with_a_tempo_word_is_still_the_title():
    """The reach that takes "Grave" fifteen spaces up took "March of the
    Lanterns" for a tempo, and "Op. 14" for the title."""
    found = read([centred("March of the Lanterns", 330, 80, wide=1700),
                  centred("Op. 14", 430, 40, wide=200)])
    assert found.best("title").text == "March of the Lanterns"
    assert found.best("subtitle").text == "Op. 14" and found.best("tempo") is None


# ------------------------------------------ the file's name as a second witness


def test_a_title_read_with_letters_missing_is_spelled_as_the_file_s_name_has_it():
    """A title set as artwork came off the page two letters short and 0 % sure;
    its file was named with the title, the part and a number."""
    assert fr.in_name("Nightfll Dnces", "003 Nightfall Dances - Trumpet 2") \
        == "Nightfall Dances"
    assert fr.in_name("Concert Piece No. 2", "Concert_Piece_No._2_score") \
        == "Concert Piece No. 2"


def test_a_file_named_for_something_else_spells_nothing():
    """Every title of 120 engraved pages against every other piece's name,
    and ten real first pages against each other's: none answered."""
    assert fr.in_name("Nightfll Dnces", "Morning Song - Trumpet 2") is None
    assert fr.in_name("Nightfll Dnces", "scan0042") is None


def test_the_part_s_name_in_a_file_s_name_is_not_a_title():
    assert fr.in_name("Percusion", "Nightfall Dances - Percussion 1") is None


def test_a_name_typed_all_in_small_letters_does_not_say_how_a_title_is_cased():
    assert fr.in_name("Nightfll Dnces", "nightfall-dances-trumpet") is None
    assert fr.in_name("NIGHTFLL DNCES", "NIGHTFALL DANCES - HORN") == "NIGHTFALL DANCES"
    assert fr.in_name("Nightfll Dnces", "NIGHTFALL DANCES - HORN") is None


def test_a_page_that_lists_the_players_says_what_each_of_them_plays():
    said = ["Percussion:", "Timpani", "(also Zill (***)", "Percussion 1:", "Tubular Bells, Marimba, Glockenspiel (*), Cabasa", "A2 Cymbals, Bass Drum (G.C.) (*)",
            "Percussion 2:", "Vibraphone, Saucer/Cup, Bongos (H-L) (**)", "(*) Share instrument", "Dur: ca. 19 min."]
    lists = fr.player_lists([line(text, 100, 100 + 40 * k, 500, 130 + 40 * k) for k, text in enumerate(said)])
    assert lists["Percussion 1"] == ["Tubular Bells", "Marimba", "Glockenspiel", "Cabasa", "A2 Cymbals", "Bass Drum (G.C.)"]
    assert lists["Percussion 2"] == ["Vibraphone", "Saucer/Cup", "Bongos (H-L)"]


def test_an_instrument_over_the_first_bar_is_not_a_second_name_for_the_part():
    found = read([centred("A Piece", 100, 60), line("Percussion 1", 110, 100, 400, 130), line("Tub. Bells", 220, 530, 380, 556)])
    assert [(i.text, i.sure) for i in found.items if i.role == "part"] == [("Percussion 1", True)]
    assert not any("Tub" in i.text for i in found.items)


def test_an_instrument_in_the_middle_over_the_first_line_is_not_the_subtitle():
    """"BD" in a frame over bar 5 was the subtitle, and the bass drum of bars
    5, 23 and 37 stayed timpani with nothing said (2027-01-01)."""
    found = read([centred("A Piece", 100, 60), centred("BD", 530, 26)])
    assert [(i.role, i.text) for i in found.items] == [("title", "A Piece")]
    assert ("subtitle", "BD") in [(i.role, i.text) for i in
                                  read([centred("A Piece", 100, 60), centred("BD", 200, 26)]).items]


def typed(text, x0, y0, tall, page=1):
    """A line a PDF states, its letters `tall`."""
    return Line(text, 1.0, (x0, y0, x0 + 12 * len(text), y0 + tall + 20), page, "head", 0,
                height=float(tall), source="pdf-text")


def headed(first, later):
    reading = Reading()
    fr.classify([centred("Nocturne", 165, 80), *first], page((600, 900), 0), True, reading)
    fr.classify(later, page((600, 900), 1), False, reading)
    fr._opening(reading)
    return reading


def test_larger_type_right_over_a_tempo_is_what_the_movement_is_called():
    """"Scherzo" over "Presto" was taken for the tempo, and the first
    movement's name was listed as words nobody could place."""
    first = [typed("Aubade", 150, 420, 32), typed("Lento (♩ = 54)", 150, 480, 28)]
    found = headed(first, [typed("Scherzo", 150, 420, 32, 2), typed("Presto (♩ = 180)", 150, 480, 28, 2)])
    assert [(m.page, m.title, m.tempo, m.first, m.sure) for m in found.movements] == [
        (1, "Aubade", "Lento (♩ = 54)", True, True), (2, "Scherzo", "Presto (♩ = 180)", False, True)]
    assert not [i for i in found.items if i.role == "other"]


def test_a_line_over_the_first_tempo_of_a_piece_with_no_other_headings_is_not_a_movement():
    first = [typed("Aubade", 150, 420, 32), typed("Lento (♩ = 54)", 150, 480, 28)]
    assert headed(first, [typed("Presto (♩ = 180)", 150, 480, 28, 2)]).movements == []
