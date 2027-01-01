"""Where one printed part ends and the next begins, from what stands at the
heads of the pages.  Every name and title here is made up; the shapes are
those of real sets (`NOTES.md`, "Several printed parts in one file")."""

from sheeets.printed_parts import Head, Line, Part, numbers, same_name, split

TITLE = Line("The Glass Harbour", 2.6, 0.35, 0.65, 14.0)
COMPOSER = Line("Anna Example", 1.1, 0.79, 0.93, 8.0)


def name(text, up=15.0, height=1.4):
    return Line(text, height, 0.07, 0.07 + 0.012 * len(text), up)


def running(text, up=9.0):
    return Line(text, 1.2, 0.5 - 0.006 * len(text), 0.5 + 0.006 * len(text), up)


def first(page, *names, title=TITLE):
    return Head(page, (title, COMPOSER, *(name(n, 15.0 - 3 * k) for k, n in enumerate(names))))


def pages(parts):
    return [part.pages for part in parts]


def test_a_title_page_with_another_name_begins_another_part():
    parts = split([first(0, "Timpani"), Head(1, (running("Timpani"),)),
                   first(2, "Percussion 1"), Head(3, (running("Percussion 1"),)),
                   first(4, "Percussion 2")])
    assert pages(parts) == [[0, 1], [2, 3], [4]]
    assert [p.name for p in parts] == ["Timpani", "Percussion 1", "Percussion 2"]


def test_a_movements_heading_does_not_begin_a_part_while_the_name_goes_on():
    movement = Line("II. Nocturne", 2.5, 0.42, 0.58, 10.0)
    parts = split([first(0, "Percussion 1"), Head(1, (movement, running("Percussion 1", 19.0)))])
    assert pages(parts) == [[0, 1]]


def test_an_instrument_over_the_first_bar_is_not_the_parts_name():
    change = Line("Xylophone", 1.0, 0.07, 0.15, 2.0)
    parts = split([first(0, "Percussion 1"), Head(1, (change,)), Head(2, (change, TITLE))])
    assert pages(parts) == [[0, 1, 2]]


def test_sticks_are_not_a_name():
    """"Wooden mallets" over the second movement of a real timpani part was
    taken for the name of another part."""
    parts = split([first(0, "Timpani"),
                   Head(1, (Line("2. The Storm", 2.4, 0.4, 0.6, 20.0), name("Wooden mallets", 6.7, 1.0)))])
    assert pages(parts) == [[0, 1]]


def test_a_page_that_says_nothing_belongs_to_the_part_before_it():
    parts = split([first(0, "Drum Kit"), Head(1), Head(2, systems=0), first(3, "Percussion 1")])
    assert pages(parts) == [[0, 1, 2], [3]]


def test_a_cover_belongs_to_the_part_after_it():
    assert pages(split([Head(0, systems=0), first(1, "Drum Kit")])) == [[0, 1]]
    assert pages(split([Head(0, systems=0), Head(1, systems=0)])) == [[0, 1]]


def test_the_title_block_again_begins_a_part_though_its_name_is_not_read():
    parts = split([first(0, "Timpani"), first(1), first(2)])
    assert pages(parts) == [[0], [1], [2]]
    assert parts[1].name == ""


def test_the_title_block_again_with_the_same_name_is_the_same_part():
    assert pages(split([first(0, "Timpani"), first(1, "Timpani")])) == [[0, 1]]


def test_two_players_whose_lists_share_an_instrument_are_two_parts():
    """A real set: "Xylophone, BD" and "Xylophone, SD" of one movement."""
    parts = split([first(0, "Xylophone, BD"), Head(1, (name("Xylophone, BD", 10.0),)),
                   first(2, "Xylophone, SD"), Head(3, (name("Xylophone, SD", 10.0),))])
    assert pages(parts) == [[0, 1], [2, 3]]


def test_songs_one_after_another_for_one_player_are_one_part():
    songs = [Line(t, 3.2, 0.3, 0.7, 11.0) for t in ("Winter Road", "Candle Song", "Little Bells")]
    assert pages(split([Head(k, (song, COMPOSER)) for k, song in enumerate(songs)])) == [[0, 1, 2]]


def test_another_number_in_a_running_header_is_another_part_and_another_word_is_not():
    parts = split([Head(0, (running("Percussion 1"),)), Head(1, (running("Percussion 2"),))])
    assert pages(parts) == [[0], [1]]
    parts = split([Head(0, (running("Percussion 1"),)), Head(1, (running("Xylophone"),))])
    assert pages(parts) == [[0, 1]]


def test_the_title_in_a_running_header_does_not_hide_the_name_in_it():
    parts = split([first(0, "Percussion 2"), Head(1, (running("The Glass Harbour - Percussion 2"),))])
    assert pages(parts) == [[0, 1]]


def test_a_players_number_is_read_in_either_order_and_a_page_number_is_not_one():
    assert numbers("Percussion II") == {"percussion": 2}
    assert numbers("2. Pl. Tambourine") == {"player": 2}
    assert numbers("Pl. 4: Timpani")["player"] == 4
    assert numbers("Snare Drum - 2") == {}
    assert numbers("Timpani") == {}             # not "Timpan I"
    assert same_name(["Percussion (1)"], ["Percussion (2)"]) is False
    assert same_name(["Percussion 1"], []) is None


def test_a_player_is_called_by_name_and_not_by_the_list_under_it():
    assert Part([0], ["Percussion 1", "Kit (4 tom-toms, hi-hat),", "Tam-tam,"]).name == "Percussion 1"
    assert Part([0], ["Timpani", "Xylophone, Triangle,"]).name == "Timpani, Xylophone, Triangle"


def test_a_loose_page_of_another_player_is_told_by_its_page_number():
    """A xylophone's page 4 stood behind the two pages of a timpani part and
    was read on as the timpani's (2026-12-31).  A player who only changes
    instrument has the next page number, and stays one part."""
    def later(page, who, header):
        return Head(page, (running(header, 9.8), name(who, 10.4)))

    timpani = [first(0, "Timpani, BD"), later(1, "Timpani, BD", "The Glass Harbour -2-")]
    assert pages(split([*timpani, later(2, "Xylophone, BD", "The Glass Harbour -4-")])) == [[0, 1], [2]]
    assert pages(split([*timpani, later(2, "Xylophone, BD", "The Glass Harbour -3-")])) == [[0, 1, 2]]
    assert pages(split([*timpani, later(2, "Xylophone, BD", "55")])) == [[0, 1, 2]]


def test_every_line_of_a_name_is_kept_and_an_abbreviation_is_one():
    (part,) = split([first(0, "Timpani, BD", "A2, Gl. Sp.")])
    assert part.name == "Timpani, BD, A2, Gl. Sp."
    assert split([first(0, "T - ro/P - ti")])[0].name == "T - ro/P - ti"


def test_a_part_whose_name_is_no_known_instrument_is_called_what_stands_in_its_corner():
    parts = split([first(0, "Timpani"), first(1, "Zugtrompete")])
    assert [p.name for p in parts] == ["Timpani", "Zugtrompete"]


def test_a_part_that_begins_without_its_title_is_not_on_its_first_page():
    parts = split([first(0, "Percussion 1"), Head(1, (running("Percussion 2"),))])
    assert [p.opens for p in parts] == [True, False]


DEDICATION = Line("Written for the Harbour Band, 2023", 1.15, 0.30, 0.70, 24.0)


def small(page, *names, title=1.47):
    return Head(page, (Line("The Glass Harbour", title, 0.35, 0.65, 14.0), COMPOSER, DEDICATION,
                       *(name(n, 17.0, 1.1) for n in names)))


def test_the_same_lines_at_the_same_places_begin_another_part_however_small_the_title_is():
    """A set of four: the title's letters 1.56 spaces tall on the first page
    and 1.47 on the third, and "Percussion 1" was read on behind the drum kit."""
    parts = split([small(0, "Drum Kit", title=1.56), Head(1, (running("Drum Kit"),)), small(2, "Percussion 1")])
    assert pages(parts) == [[0, 1], [2]]
    assert parts[1].name == "Percussion 1" and parts[1].opens


def test_a_title_written_by_hand_and_not_read_does_not_hide_that_a_part_begins():
    """A set of two in a handwritten face: of the heads only the composer, the
    arranger and something at the left margin were read, the names wrong."""
    arranger = Line("Arr: Ben Sample", 1.25, 0.80, 0.93, 11.0)
    parts = split([Head(0, (COMPOSER, arranger, name("SNA2e DouM", 25.0))),
                   Head(1, (running("The Glass Harbour - SNA"),)),
                   Head(2, (COMPOSER, arranger, name("Base Deum, L.C.", 25.0)))])
    assert pages(parts) == [[0, 1], [2]]
    assert parts[1].name == "Base Deum, L.C."


def test_a_page_that_repeats_the_whole_head_with_the_name_goes_on_with_the_part():
    assert pages(split([small(0, "Drum Kit"), small(1, "Drum Kit")])) == [[0, 1]]
    assert pages(split([small(0), small(1)])) == [[0, 1]]
    other = Head(1, (Line("Another Song", 1.47, 0.40, 0.60, 14.0), COMPOSER, name("Drum Klt", 17.0)))
    assert pages(split([small(0, "Drum Kit"), other])) == [[0, 1]]
