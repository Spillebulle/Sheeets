"""A MobileSheets backup read as data, and its annotations as Sheeets markings.

The backup is made in code (`tests/msb_fixture.py`) the way the owner's
real one is laid out; no real music.
"""

import re
import struct
from pathlib import Path

import pytest

from sheeets.imports import mobilesheets as ms
from sheeets.server import import_marks as im
from tests import msb_fixture as fx

APP = Path(__file__).resolve().parent.parent / "app" / "src" / "lib"


def songs():
    return [
        {"title": "First Light", "composers": ["A. Writer"], "artists": ["Some Band"],
         "files": [(1, fx.pdf(2), "")], "bookmarks": [("Coda", 1)], "crops": [(0, 20, 30)],
         "annotations": [
             {"type": 1, "page": 1, "strokes": [[(100, 200), (110, 210)], [(300, 400), (310, 420)]],
              "width": 1.4},
             {"type": 3, "page": 0, "values": [100.0, 200.0], "symbol": "p", "stamp_size": 19.04},
         ]},
        {"title": "Second Wind", "files": [(1, fx.pdf(3, words="other"), "3,1"), ("audio", None, "")]},
        {"title": "Words Only", "files": [(2, b"just words", "")]},
    ]


@pytest.fixture
def made(tmp_path):
    return fx.backup(tmp_path / "lib.msb", songs(), [("Concert", [1, 0, 2], {0: "start soft"})])


def test_the_container_is_found_without_reading_the_files(made):
    with open(made, "rb") as f:
        found = ms.read_container(f)
    assert found.version == 6
    assert found.settings == ["default", "annotation_settings"]
    assert sorted(found.media) == [1, 2, 3]
    assert [p.length for p in found.media[2]][1] == len(b"ID3fake")       # its recording, after the PDF
    with open(made, "rb") as f:
        assert ms.read_part(f, found.media[1][0]).startswith(b"%PDF")


def test_something_that_is_not_a_backup_is_refused_in_a_sentence(tmp_path):
    other = tmp_path / "x.msb"
    other.write_bytes(b"PK\x03\x04 a zip, not a backup")
    with pytest.raises(ms.NotABackup, match="not a MobileSheets backup"):
        ms.read_library(other)


def test_a_backup_cut_short_is_said(tmp_path):
    cut = fx.backup(tmp_path / "cut.msb", songs(), cut=2000)
    with pytest.raises(ms.NotABackup, match="part way"):
        ms.read_library(cut)


def test_the_library_holds_songs_files_names_and_set_lists_in_their_order(made):
    library, _ = ms.read_library(made)
    by = {s.title: s for s in library.songs}
    assert library.database_version == 61
    first = by["First Light"]
    assert first.composers == ["A. Writer"] and first.artists == ["Some Band"]
    assert [f.kind for f in first.files] == ["pdf"] and first.files[0].part is not None
    assert first.bookmarks == [("Coda", 1)] and first.cropped == 1
    assert [f.kind for f in by["Second Wind"].files] == ["pdf", "audio"] and by["Second Wind"].audio == 1
    assert by["Second Wind"].files[0].page_order == "3,1"
    # the order is the order the entries were made in, not the songs' order
    assert library.setlists[0].name == "Concert"
    assert library.setlists[0].songs == [2, 1, 3]
    assert library.setlists[0].notes == {1: "start soft"}


def test_a_pen_annotation_is_read_as_its_strokes_and_width(made):
    library, _ = ms.read_library(made)
    pen = next(a for s in library.songs for a in s.annotations if a.kind == "pen")
    assert pen.page == 1 and pen.page_size == (595.0, 842.0) and pen.version == 3
    assert pen.strokes == [[(100, 200), (110, 210)], [(300, 400), (310, 420)]]
    assert pen.width == pytest.approx(1.4) and pen.colour == 0xFFFF0000


@pytest.mark.parametrize("order,count,pages", [
    ("", 3, [1, 2, 3]), ("1-3,5", 5, [1, 2, 3, 5]), ("3-1", 3, [3, 2, 1]),
    ("2,9", 3, [2]), ("22", 24, [22]), ("1-x", 3, [])])
def test_a_page_order_is_the_pages_shown(order, count, pages):
    assert ms.expand_pages(order, count) == pages


def test_strokes_with_their_own_widths_are_split_at_each_max_pair():
    flag0 = [0.0, 10.0, 2.0, 1, 2, 3, 4, fx.FLT_MAX, fx.FLT_MAX, 5, 6, fx.FLT_MAX, fx.FLT_MAX]
    assert ms.decode_strokes(flag0) == (2.0, [[(1, 2), (3, 4)], [(5, 6)]])
    flag1 = [1.0, 4.0, 2.0, 1, 2, 3, 4, fx.FLT_MAX, fx.FLT_MAX, 2.0, 3.0, 5, 6, 7, 8]
    assert ms.decode_strokes(flag1) == (2.0, [[(1, 2), (3, 4)], [(5, 6), (7, 8)]])


# ------------------------------------------------------------ the markings


def ann(**kw):
    base = dict(id=1, page=0, type=1, kind="pen", page_size=(595.0, 842.0), version=3)
    base.update(kw)
    return ms.Annotation(**base)


PAGE = im.Page(595, 842, 2)


def test_a_pen_stroke_lands_where_it_was_drawn_in_page_widths():
    made = im.convert(ann(strokes=[[(297.5, 421.0), (357.0, 421.0)]], width=1.4, colour=0xFFFF0000), PAGE)
    (ink,) = made.markings
    assert ink["anchor"] == {"surface": "scan", "page": 2, "x": pytest.approx(0.55, abs=1e-5),
                             "y": pytest.approx(421 / 595, abs=1e-5)}
    # 59.5 points across, half of it either side of the anchor, in units
    half = (29.75 / 595) / im.SCAN_UNIT
    assert ink["points"] == [pytest.approx(-half, abs=1e-4), 0.0, 0.5, pytest.approx(half, abs=1e-4), 0.0, 0.5]
    assert ink["width"] == pytest.approx(1.4 / 595 / im.SCAN_UNIT, abs=1e-4)
    assert ink["tool"] == "pen" and ink["colour"] == "red" and ink["layer"] == "mine"
    assert ink["from"]["colour"] == "#FF0000"


def test_a_page_shown_at_another_size_takes_the_marking_by_fraction():
    big = im.Page(1190, 1684, 1)                     # the same page drawn twice the size
    made = im.convert(ann(strokes=[[(297.5, 421.0)]]), big)
    assert made.markings[0]["anchor"]["x"] == pytest.approx(0.5)
    assert made.markings[0]["anchor"]["y"] == pytest.approx(421 / 595, abs=1e-5)


def test_each_stroke_of_one_drawing_is_its_own_marking():
    made = im.convert(ann(strokes=[[(1, 1), (2, 2)], [(5, 5), (6, 6)]]), PAGE)
    assert len(made.markings) == 2 and len({m["id"] for m in made.markings}) == 2


def test_a_highlighter_is_a_highlighter_in_the_nearest_highlight():
    made = im.convert(ann(type=2, kind="highlighter", colour=0x80FFFF00, strokes=[[(1, 1), (9, 1)]],
                          width=12), PAGE)
    assert made.markings[0]["tool"] == "highlighter" and made.markings[0]["colour"] == "yellow"


@pytest.mark.parametrize("argb,ink", [
    (0xFFFF0000, "red"), (0xFF000000, "black"), (0xFFFFFFFF, "white"), (0xFF9E9E9E, "black"),
    (0xFFBEBEBE, "black"), (0xFFFFC107, "orange"), (0xFF0000FF, "blue"), (0xFF00BF00, "green"),
    (0xFF03A9F4, "blue"), (0xFFFAFAFA, "white"), (0xFF800080, "red")])
def test_a_colour_becomes_the_nearest_ink_and_a_grey_is_never_white(argb, ink):
    assert im.ink_for(argb) == ink


def test_a_known_stamp_is_the_same_sign_centred_where_it_was():
    made = im.convert(ann(type=3, kind="stamp", values=[100.0, 200.0], symbol="F", stamp_size=19.04,
                          colour=0xFF000000), PAGE)
    (stamp,) = made.markings
    assert stamp["kind"] == "stamp" and stamp["stamp"] == "dyn-mf" and stamp["colour"] == "black"
    assert stamp["anchor"]["x"] == pytest.approx(100 / 595, abs=1e-5)
    assert stamp["anchor"]["y"] == pytest.approx(200 / 595, abs=1e-5)
    assert stamp["size"] == pytest.approx(1.0, abs=0.01)    # a 19 pt sign on a 595 pt page


def test_a_stamp_without_an_equivalent_is_kept_as_its_character_and_said():
    made = im.convert(ann(type=3, kind="stamp", values=[100.0, 200.0], symbol="/", stamp_size=18), PAGE)
    assert made.markings[0]["kind"] == "text" and made.markings[0]["text"] == "/"
    assert "no stamp for its sign" in made.left_out


def test_a_picture_stamp_is_not_brought_and_says_why():
    made = im.convert(ann(type=3, kind="stamp", values=[1.0, 2.0], stamp_file="mine.png"), PAGE)
    assert made.markings == [] and "picture" in made.left_out


def test_a_hairpin_is_drawn_from_its_point_to_its_opening():
    made = im.convert(ann(type=6, kind="shape", draw_mode=4, values=[100.0, 300.0, 200.0, 300.0, 6.0]), PAGE)
    pts = made.markings[0]["points"]
    xs, ys = pts[0::3], pts[1::3]
    assert xs[0] == xs[2] > xs[1]                  # open at the right: a crescendo
    assert ys[2] - ys[0] == pytest.approx(6 / 595 / im.SCAN_UNIT, abs=1e-3)
    assert made.markings[0]["from"]["shape"] == "crescendo"


def test_a_flat_rectangle_is_a_line_and_a_filled_one_says_it_is_an_outline():
    line = im.convert(ann(type=6, kind="shape", draw_mode=2, values=[10.0, 20.0, 30.0, 20.0]), PAGE)
    assert len(line.markings[0]["points"]) == 6 and line.left_out == ""
    box = im.convert(ann(type=6, kind="shape", draw_mode=2, values=[10.0, 20.0, 30.0, 40.0],
                         fill=0xFFFF0000), PAGE)
    assert len(box.markings[0]["points"]) == 15 and "outline" in box.left_out


def test_a_text_box_is_text_at_its_top_left():
    made = im.convert(ann(type=0, kind="text", values=[59.5, 100.0, 200.0, 140.0], text="watch!",
                          font_size=19.04, colour=0xFF0000FF), PAGE)
    (text,) = made.markings
    assert text["text"] == "watch!" and text["colour"] == "blue"
    assert text["anchor"]["x"] == pytest.approx(0.1) and text["size"] == pytest.approx(1.0, abs=0.01)


def test_an_annotation_from_before_mobilesheets_3_is_placed_by_its_zoom():
    old = ann(version=0, page_size=(0.0, 0.0), zoom=(2.0, 2.0), strokes=[[(595.0, 842.0)]])
    made = im.convert(old, PAGE)
    assert made.markings[0]["anchor"]["x"] == pytest.approx(0.5)


def test_an_unknown_kind_is_said_not_dropped():
    made = im.convert(ann(type=9, kind="unknown"), PAGE)
    assert made.markings == [] and "type 9" in made.left_out


def test_the_converter_speaks_the_interfaces_units_inks_and_stamps():
    marks = (APP / "marks.ts").read_text(encoding="utf-8")
    assert f"SCAN_UNIT = {im.SCAN_UNIT};" in marks
    viewer = (APP / "viewer.ts").read_text(encoding="utf-8")
    for name in [*im.INKS, *im.HIGHLIGHTS, "white"]:
        assert re.search(rf"\b{name}: {{ label", viewer), name
    stamps = (APP / "stamps.ts").read_text(encoding="utf-8")
    known = set(re.findall(r'stamp\("([a-z0-9-]+)"', stamps))
    known |= {f"dyn-{d}" for d in re.findall(r'\["([a-z]+)", "E5', stamps)}
    assert set(im.STAMPS.values()) <= known, set(im.STAMPS.values()) - known
