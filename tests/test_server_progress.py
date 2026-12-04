"""Progress lines from `transcribe` and `two_engines`, read as counts.

The strings are copied from what those modules print (transcribe.py `say(...)`
around "reading N page(s)", two_engines.py "first engine:"/"second engine:"),
so a change of wording there fails here rather than freezing a progress bar.
"""

from sheeets.server.progress import Tracker


def test_three_readings_of_two_pages_count_to_six():
    track = Tracker()
    event = track.feed("reading 2 page(s) with audiveris, 3 ways each "
                       "(levels-fit25, levels-fit30, levels-fit20)")
    assert (event.done, event.total) == (0, 6)
    for line in ["  page 1 read (levels-fit25)", "  page 2 read (levels-fit25)",
                 "  page 1 read (levels-fit30)"]:
        event = track.feed(line)
    assert (event.done, event.total) == (3, 6)


def test_the_second_engine_starts_its_own_count():
    track = Tracker()
    assert track.feed("first engine: copisteria").stage == "Reading with copisteria"
    track.feed("reading 1 page(s) with copisteria")
    assert track.feed("  page 1 read (plain)").done == 1
    event = track.feed("second engine: audiveris")
    assert event.stage == "Checking with audiveris"
    assert (event.done, event.total) == (None, None)
    assert track.feed("reading 1 page(s) with audiveris, 3 ways each (a, b, c)").total == 3


def test_a_failed_page_still_counts_as_done():
    track = Tracker()
    track.feed("reading 2 page(s) with audiveris")
    event = track.feed("  FAILED page 1 (plain reading): engine crashed")
    assert event.done == 1


def test_an_unknown_line_keeps_the_count():
    track = Tracker()
    track.feed("reading 2 page(s) with audiveris")
    track.feed("  page 1 read (plain)")
    event = track.feed("the page numbers its bars (3 of 4 systems carry a number)")
    assert (event.done, event.total) == (1, 2)
    assert event.line.startswith("the page numbers")


def test_done_never_passes_the_total():
    track = Tracker()
    track.feed("reading 1 page(s) with audiveris")
    track.feed("  page 1 read (plain)")
    assert track.feed("  page 1 read (plain)").done == 1


def test_the_second_time_with_one_engine_is_a_stage_of_its_own():
    track = Tracker()
    track.feed("first engine: copisteria")
    track.feed("reading 2 page(s) with copisteria")
    track.feed("  page 1 read (plain)")
    assert track.feed("copisteria once more, another way").stage ==         "Reading a second time with copisteria"
    assert track.feed("  again: reading 2 page(s) with copisteria").total == 2
    assert track.feed("  again: page 1 read (deskew)").done == 1
