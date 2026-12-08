"""A PDF's own drawing of a page (`vector`).

The PDFs are made in each test with PyMuPDF: a few lines, a box, some words.
No music font and no score.  The figures in the docstrings are from
`NOTES.md`, "Marks from the page's own drawing (2026-12-02)".
"""

import numpy as np
import pymupdf

from sheeets import drawn, vector


def _pdf(tmp_path, draw, name="page.pdf"):
    document = pymupdf.open()
    page = document.new_page(width=200, height=100)
    draw(page)
    path = tmp_path / name
    document.save(path)
    document.close()
    return path


def _lines(page):
    for y in range(20, 70, 10):
        page.draw_line((10, y), (190, y), width=0.5)
    page.draw_rect(pymupdf.Rect(50, 2, 62, 14), width=0.5)
    page.insert_text((53, 12), "A", fontsize=10)
    for n in range(40):                 # enough drawn for a page of music
        page.draw_line((10 + 4 * n, 80), (10 + 4 * n, 90), width=0.5)


def test_a_drawn_page_gives_its_lines_boxes_and_characters_in_the_pictures_pixels(tmp_path):
    """The picture is 3 pixels to the point, so a line from 10 to 190 points
    runs from 30 to 570, and the letter's pen stands at three times its place."""
    layer = vector.read(_pdf(tmp_path, _lines), 1, 600, 300)
    assert layer is not None and abs(layer.scale - 3) < 1e-6
    staff = [s for s in layer.strokes if s.length > 500]
    assert len(staff) == 5
    assert abs(staff[0].x0 - 30) < 1 and abs(staff[0].x1 - 570) < 1
    (letter,) = [g for g in layer.glyphs if g.text == "A"]
    assert abs(letter.x - 159) < 2 and abs(letter.y - 36) < 2
    (box,) = [b for b in layer.boxes if not b.filled]
    assert abs(box.x0 - 150) < 1 and abs(box.y1 - 42) < 1


def test_a_scan_has_no_layer_even_with_recognised_text_over_it(tmp_path):
    """Two of the fleet's eight scanned PDFs carry a few characters of text
    over the picture.  A page mostly covered by a picture is a scan, and
    whatever is written over it was read off it by somebody's OCR."""
    def draw(page):
        picture = pymupdf.Pixmap(pymupdf.csGRAY, pymupdf.IRect(0, 0, 40, 20), False)
        picture.clear_with(200)
        page.insert_image(page.rect, pixmap=picture)
        _lines(page)
    assert vector.read(_pdf(tmp_path, draw), 1, 600, 300) is None


def test_a_character_numbered_as_a_tab_is_a_sign_and_a_space_is_not():
    """LilyPond's music font, cut down, numbers its characters from 0: on one
    generated page 60 rests and flags were numbered 9 to 13 and dropped as
    blanks, and bars were added up without them."""
    assert not any(vector._blank(chr(code)) for code in (0, 9, 10, 11, 12, 13, ord("q")))
    assert all(vector._blank(text) for text in ("", " ", chr(0xA0)))


def test_a_page_with_hardly_anything_drawn_has_no_layer(tmp_path):
    def draw(page):
        page.insert_text((20, 20), "Page 1", fontsize=10)
    assert vector.read(_pdf(tmp_path, draw), 1, 600, 300) is None


def test_a_picture_of_another_shape_than_the_page_has_no_layer(tmp_path):
    """A picture that was cropped or stretched after it was made is not the
    page the drawing describes."""
    assert vector.read(_pdf(tmp_path, _lines), 1, 600, 400) is None
    assert vector.read(_pdf(tmp_path, _lines), 2, 600, 300) is None
    assert vector.read(tmp_path / "page.png", 1, 600, 300) is None


def test_a_layer_is_used_only_on_a_picture_its_lines_lie_on(tmp_path):
    layer = vector.read(_pdf(tmp_path, _lines), 1, 600, 300)
    ink = np.zeros((300, 600), bool)
    for y in range(60, 210, 30):
        ink[y - 1:y + 2, 30:570] = True
    for n in range(40):
        ink[240:270, 30 + 12 * n - 1:30 + 12 * n + 2] = True
    ink[6:42, 150:186] = True
    assert vector.registered(layer, ink)
    assert not vector.registered(layer, np.roll(ink, 15, axis=0))   # the picture moved
    assert not vector.registered(layer, np.zeros_like(ink))


def test_the_edges_of_a_filled_shape_are_not_lines(tmp_path):
    """A beam is drawn as a filled four-sided shape.  Its edges, taken for
    lines, were 152 slanted "strokes" on one page of a drum-kit part, where
    two lines that open are a hairpin."""
    def draw(page):
        _lines(page)
        page.draw_polyline([(20, 30), (60, 26), (60, 29), (20, 33)], fill=(0, 0, 0),
                           closePath=True, width=0)
    layer = vector.read(_pdf(tmp_path, draw), 1, 600, 300)
    assert not [s for s in layer.strokes if abs(s.y1 - s.y0) > 2 and s.length > 60]


def _layer(glyphs):
    return vector.Layer(glyphs=[vector.Glyph("Music", code, x, y, 40.0) for code, x, y in glyphs])


def test_a_character_is_what_the_detector_called_the_ink_where_it_stands():
    """A browser that printed a part to PDF again moved 21 of its music
    font's 38 characters to private codes, so no table of codes can say
    what a character is.  The detector can: of that part's 557 glyphs of one
    code it boxed 540 as an accent, and that makes all 557 accents, each
    with the box an accent has about its pen."""
    glyphs = [(0xE00B, 100.0 * n, 50.0) for n in range(1, 6)]
    seen = [("artic_acc", [100.0 * n, 38.0, 100.0 * n + 23, 50.0]) for n in range(1, 5)]
    found = vector.glyph_classes({1: _layer(glyphs)}, {1: seen})
    name, (left, top, right, bottom) = found[("Music", 0xE00B)]
    assert name == "artic_acc"
    assert (left, top, right, bottom) == (0.0, -12.0, 23.0, 0.0)


def test_a_notehead_boxed_as_several_note_values_is_still_a_note():
    """A black head is `note_16th` on one stem and `note_quarter` on another:
    no one class has four votes in five, the sort of sign does."""
    glyphs = [(0x40, 100.0 * n, 50.0) for n in range(1, 7)]
    seen = [(f"note_{value}", [100.0 * n, 42.0, 100.0 * n + 16, 58.0])
            for n, value in zip(range(1, 7), ["16th", "quarter", "eighth"] * 2)]
    assert vector.glyph_classes({1: _layer(glyphs)}, {1: seen})[("Music", 0x40)][0] == "note"


def test_a_rest_drawn_just_off_its_pen_takes_the_class_of_the_rest_box_beside_it():
    """The whole-bar rest of one notation program's font stands 7 px over its
    pen (a 55 px font), so its pen was in no box and the character had no
    class; the bars of rest the first engine dropped at the end of a line
    were then not put in (the owner's new part A, bars 167-168)."""
    layer = vector.Layer(glyphs=[vector.Glyph("Music", 0x2211, 100.0 * n, 50.0, 55.0, 100.0 * n + 16)
                                 for n in range(1, 6)])
    seen = [("mRest_measure", [100.0 * n, 36.0, 100.0 * n + 16, 43.0]) for n in range(1, 6)]
    assert vector.glyph_classes({1: layer}, {1: seen})[("Music", 0x2211)][0] == "mRest_measure"


def test_only_a_rest_box_is_taken_for_a_character_off_its_pen():
    """The wider look is for a rest drawn off its pen; a head or an accent
    whose pen stands outside its box is still not given that box's class."""
    layer = vector.Layer(glyphs=[vector.Glyph("Music", 0x40, 100.0 * n, 50.0, 55.0, 100.0 * n + 16)
                                 for n in range(1, 6)])
    seen = [("artic_acc", [100.0 * n, 36.0, 100.0 * n + 16, 43.0]) for n in range(1, 6)]
    assert vector.glyph_classes({1: layer}, {1: seen}) == {}


def test_a_character_seen_too_seldom_or_as_two_things_is_given_no_class():
    """Fewer than three votes, or less than four in five for one sort, and
    nothing is said: the box round a whole bar is never a vote."""
    glyphs = [(1, 100.0, 50.0), (1, 200.0, 50.0),
              *[(2, 100.0 * n, 150.0) for n in range(1, 7)]]
    seen = [("fermata", [95.0, 30.0, 130.0, 52.0]), ("fermata", [195.0, 30.0, 230.0, 52.0]),
            ("measure", [0.0, 0.0, 900.0, 300.0]),
            *[("flag" if n % 2 else "accid_sharp", [100.0 * n, 140.0, 100.0 * n + 12, 160.0])
              for n in range(1, 7)]]
    assert vector.glyph_classes({1: _layer(glyphs)}, {1: seen}) == {}


def _mark(code, outline, x=0.0, font="Music"):
    return vector.Glyph(font, code, x, 0.0, 20.0, x + 5, outline)


def test_a_font_numbered_anew_on_every_page_has_one_code_a_sign_again():
    """A part printed to PDF by a browser (2026-12-04): 0xe01a was a flat on
    one page, a head on the next and a rest on the third, so no character had a
    name and none of 599 bars could be held against the page's drawing."""
    layers = {1: vector.Layer(scale=1.0, marks=[_mark(0xE001, "flat"), _mark(0xE002, "head"), _mark(51, "3")]),
              2: vector.Layer(scale=1.0, marks=[_mark(0xE001, "head"), _mark(0xE002, "rest"), _mark(51, "3'")])}
    assert vector.same_signs(layers) == ["Music"]
    (flat, head, three), (head2, rest, three2) = layers[1].marks, layers[2].marks
    assert head.key == head2.key and len({flat.key, head.key, rest.key}) == 3
    assert three.code == three2.code == 51           # what it says is what it is


def test_a_font_that_keeps_its_codes_is_left_as_it_is():
    layers = {page: vector.Layer(scale=1.0, marks=[_mark(0xE001, "flat"), _mark(0xE002, "head")])
              for page in (1, 2)}
    assert vector.same_signs(layers) == []
    assert [m.code for m in layers[2].marks] == [0xE001, 0xE002]


def test_a_character_s_outline_is_the_same_wherever_it_stands(tmp_path):
    def draw(page):
        _lines(page)
        page.insert_text((80, 40), "AB A", fontsize=14)

    layer = vector.read(_pdf(tmp_path, draw), 1, 600, 300)
    by = {}
    for mark in layer.marks:
        by.setdefault(mark.text, set()).add(mark.outline)
    assert len(by["A"]) == len(by["B"]) == 1 and by["A"] != by["B"] and "" not in by["A"]


def test_words_set_upright_along_the_edge_are_not_on_the_page(tmp_path):
    """A publisher's order number, beside the staves: its 8 was bar 78."""
    def draw(page):
        _lines(page)
        page.insert_text((6, 60), "7368", fontsize=8, rotate=90)

    layer = vector.read(_pdf(tmp_path, draw), 1, 600, 300)
    assert [m.text for m in layer.marks] == [g.text for g in layer.glyphs] == ["A"]


def test_a_subset_tag_is_taken_off_however_the_library_writes_it():
    assert vector.family("ABCDEF+Maestro") == vector.family("ABCDEFå¼«Maestro") == "Maestro"
    assert vector.family("Maestro") == "Maestro"


def test_a_frame_with_rounded_corners_is_a_box_as_one_with_square_ones_is(tmp_path):
    """One publisher's rehearsal marks: not one of 63 on a part was read."""
    def draw(page):
        _lines(page)
        page.draw_rect(pymupdf.Rect(100, 2, 116, 14), width=0.5, radius=0.2)
        page.insert_text((102, 12), "26", fontsize=10)

    layer = vector.read(_pdf(tmp_path, draw), 1, 600, 300)
    assert [m.text for m in drawn.rehearsal_marks(layer)] == ["A", "26"]
