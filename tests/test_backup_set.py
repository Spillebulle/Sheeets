"""The measuring set made from a MobileSheets backup (`tools/backup_set.py`):
how a page and a piece are classed, which work a song belongs to, how the
split keeps a work on one side, and how a bar the drawing differs from is
put in a fault class."""

import backup_set as bs


def test_a_page_covered_by_a_picture_with_little_drawn_is_a_scan():
    assert bs.page_class(paths=12, chars=30, picture=0.98) == "scan"


def test_a_picture_with_music_drawn_over_it_is_mixed():
    assert bs.page_class(paths=900, chars=10, picture=0.95) == "mixed"


def test_many_paths_and_no_picture_is_drawn_and_many_characters_font_drawn():
    assert bs.page_class(paths=1200, chars=400, picture=0.02) == "drawn"
    assert bs.page_class(paths=40, chars=2500, picture=0.0) == "font-drawn"


def test_a_page_with_almost_nothing_on_it_is_empty_and_says_nothing_of_the_piece():
    assert bs.page_class(paths=3, chars=40, picture=0.0) == "empty"
    assert bs.piece_class(["empty", "scan", "scan"]) == "scan"
    assert bs.piece_class(["empty"]) == "empty"


def test_drawn_and_font_drawn_pages_are_a_drawn_piece_but_a_scan_among_them_is_mixed():
    assert bs.piece_class(["drawn", "font-drawn"]) == "drawn"
    assert bs.piece_class(["drawn", "scan"]) == "mixed"


def test_the_family_is_the_first_the_names_give():
    assert bs.family("X - Timpani") == "timpani"
    assert bs.family("X - Trommesett") == "drum kit"
    assert bs.family("X - Vibrafon") == "mallets"
    assert bs.family("X - Percussion 2") == "percussion"
    assert bs.family("X - Alto") == "unknown"


def test_the_parts_of_one_work_are_one_work():
    assert bs.work_of("Some Piece - Percussion 1") == bs.work_of("Some Piece - Timpani")
    assert bs.work_of("Some Piece (u solo) - Perc 2") == bs.work_of("Some Piece - Perc 3")
    assert bs.work_of("A og B - x") == bs.work_of("A and B for Brass Band - y")


def test_a_page_order_is_read_as_mobilesheets_writes_it():
    assert bs.pages_of("1-3,5", 10) == [0, 1, 2, 4]
    assert bs.pages_of("", 3) == [0, 1, 2]
    assert bs.pages_of("57-58", 58) == [56, 57]
    assert bs.pages_of("9-12", 10) == [8, 9]          # past the end left out


def _piece(pid, group, klass="drawn", family="percussion", seen=False):
    return bs.Piece(pid, 0, 1, 1, [klass], klass, family, 1.0, "part", group, seen_before=seen)


def test_the_split_keeps_a_work_on_one_side_and_holds_out_about_a_third():
    pieces = [_piece(f"bk-{n:03d}", f"w-{n // 2:03d}") for n in range(60)]
    bs.split(pieces, seed=1)
    for a, b in zip(pieces[::2], pieces[1::2]):
        assert a.side == b.side
    held = sum(p.side == "held-out" for p in pieces)
    assert 18 <= held <= 22


def test_a_work_the_reading_was_tuned_on_is_never_held_out():
    pieces = [_piece(f"bk-{n:03d}", f"w-{n:03d}", seen=True) for n in range(9)]
    bs.split(pieces, seed=3)
    assert {p.side for p in pieces} == {"finding"}


def test_each_kind_of_difference_is_its_own_fault_class():
    assert bs.fault_of(["the original draws 3 head(s) in this bar and the reading has 2 note(s)"]) \
        == "heads in the bar"
    assert bs.fault_of(["the original draws 3/4 and the reading has 4/4"]) == "metre"
    assert bs.fault_of(["at beat 2 a head is drawn 1 step(s) higher than the reading's note"]) \
        == "pitch (place)"
    assert bs.fault_of(["at beat 1 the note sounds flat by the signs drawn and the reading has it "
                        "natural"]) == "accidental"
    assert bs.fault_of(["at beat 1 the original draws a quarter rest and the reading has a quarter"]) \
        == "rest for note"
    assert bs.fault_of(["at beat 1 the original draws a dotted eighth and the reading has a eighth"]) \
        == "value"
    assert bs.fault_of(["something new"]) == "other"
