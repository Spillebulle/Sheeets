"""The order a piece's doubts are shown in: one order over every kind.

Measured on 2026-11-13 on 100 real piano systems with answer keys (the fresh
hundred; `NOTES.md`, "One review order over every doubt"), and held against
the first hundred afterwards.  The figures in the docstrings are wrong bars
of the finished files that a doubt has named once the first tenth, quarter
and half of each file's doubts have been read, of 246 (fresh) and 203 (first).
"""
from sheeets import (dropped_bars, extra_bars, frame, missing_bars, repeat_signs, rest_counts, review, rhythm,
                     transcribe, two_engines as two, witness)
from sheeets.transcribe import Doubt

DIFFER = two.ENGINES_DIFFER


def test_every_doubt_is_in_the_order_once():
    """An order, never a filter: text, a record of a change, a doubt with no
    bar and a doubt of a kind nothing here names are all in it."""
    doubts = [Doubt("text", "titles", resolved="listed"), Doubt(DIFFER, "a", measure=3),
              Doubt("something-new", "b"), Doubt("something-new", "c", measure=1),
              Doubt(frame.KIND, "d", measure=2, resolved="written as printed"),
              Doubt(two.NOT_CHECKED, "e", measure=0), Doubt(missing_bars.KIND, "f")]
    assert sorted(review.order(doubts)) == list(range(len(doubts)))
    assert review.order([]) == []


def test_a_doubt_on_a_bar_comes_before_the_words_and_the_records_of_changes():
    """As shipped the sidecar's order stood, and `text` (one a file, always
    resolved, naming no bar) was the first doubt of all 100 files: 15 / 74 /
    141 wrong bars reached, where a random order reaches 43 / 82 / 141, and
    the first doubt of a file was on a wrong bar 8 times in 100.  With the
    open doubts on a bar first: 78 / 137 / 199 and 67."""
    doubts = [Doubt(transcribe.TEXT, "titles", resolved="listed"),
              Doubt(frame.KIND, "rewritten", measure=1, resolved="written as printed"),
              Doubt(DIFFER, "a", measure=4, confidence=0.9),
              Doubt(transcribe.BAR_LENGTH, "b", measure=2)]
    assert review.order(doubts) == [2, 3, 1, 0]


def test_a_bar_the_first_engine_read_two_ways_comes_before_any_other_bar():
    """Open `engines-differ` bars of the fresh hundred: the second reading
    differing, 151 wrong of 197; agreeing, 75 of 262; not read again, 9 of
    20.  Then the least sure first.  Without the second reading (confidence
    alone) the order reaches 75 / 128 / 193 against 78 / 137 / 199, and
    56 / 102 / 158 against 74 / 121 / 166 on the first hundred."""
    doubts = [Doubt(DIFFER, "a", measure=4, confidence=0.2),
              Doubt(DIFFER, "b", measure=6, confidence=0.9, reread_differs=True),
              Doubt(DIFFER, "c", measure=7, reread_differs=False),
              Doubt(DIFFER, "d", measure=2, confidence=0.5, reread_differs=True),
              Doubt(DIFFER, "e", measure=1, reread_differs=True)]
    assert review.order(doubts) == [3, 1, 4, 0, 2]


def test_a_bar_only_the_first_engine_read_twice_stands_with_those_it_read_two_ways():
    """`second-reading-differs` is the same mark on a bar the second engine
    did not check: 8 wrong of 14 on a scored bar over the two hundreds.  It
    has no confidence, so it is last among them.  Worth nothing either way in
    the curve (78 / 137 / 199 both ways); put there because it is the same
    statement."""
    doubts = [Doubt(DIFFER, "a", measure=4, confidence=0.2),
              Doubt(two.REREAD_DIFFERS, "b", measure=6),
              Doubt(DIFFER, "c", measure=2, confidence=0.5, reread_differs=True)]
    assert review.order(doubts) == [2, 1, 0]


def test_a_doubt_of_another_kind_on_a_bar_stands_among_the_differing_bars_with_no_confidence():
    """`printed-signature` is on a wrong bar 12 times of 13 and
    `detections-differ` 29 of 38, and putting them first was *worse*: 76 /
    133 / 192 against 78 / 137 / 199 (70 / 119 / 160 against 74 / 121 / 166 on
    the first hundred).  All but four of those doubts are on a bar an
    `engines-differ` doubt already names, so a place at the top is a place
    spent on a bar already reached; and where no `engines-differ` doubt is on
    the bar, 0 of 12 were wrong.  So the kind decides nothing: such a doubt
    has no second reading and no confidence and goes where a differing bar
    with neither would, in bar order with those."""
    doubts = [Doubt(two.PRINTED, "a", measure=1), Doubt(DIFFER, "b", measure=5, confidence=0.99),
              Doubt(witness.KIND, "c", measure=3), Doubt(DIFFER, "d", measure=2),
              Doubt(DIFFER, "e", measure=7, confidence=0.3, reread_differs=True)]
    assert review.order(doubts) == [4, 1, 0, 3, 2]


def test_a_bar_the_checker_s_own_other_reading_holds_is_last_of_the_open_bars():
    """The file's bar was right on 39 of 39 such bars of the fresh hundred
    and 71 of 73 over three hundreds.  Where the first engine's second
    reading differed as well: 5 of 5 right here, 14 of 16 over every set, so
    the mark puts the bar last whatever the second reading said (it used to
    stay first then).  Still listed, still open."""
    doubts = [Doubt(DIFFER, "a", measure=4, confidence=0.2, checker_agrees=1),
              Doubt(DIFFER, "b", measure=6, confidence=0.9, checker_agrees=0),
              Doubt(DIFFER, "c", measure=7),
              Doubt(DIFFER, "d", measure=2, confidence=0.5, reread_differs=True, checker_agrees=2),
              Doubt(DIFFER, "e", measure=1, confidence=0.7, reread_differs=True),
              Doubt(frame.KIND, "f", measure=9, resolved="written as printed")]
    assert review.order(doubts) == [4, 1, 2, 0, 3, 5]


def test_bars_the_page_has_and_the_file_lacks_come_first_of_all():
    """A wrong note is one note; a bar that is not in the file is all of
    them, and no doubt on a bar can point at it.  `missing-bars` on the fresh
    hundred: 5 doubts, 4 on a file that is short of the key (three lack 8
    bars between them, one lacks a staff).  First of all it costs 3 wrong
    bars in the first tenth and quarter (75 / 134 / 199) and reaches 8 bars
    of the key nothing else reaches.  `bar-count` and `page-failed` say the
    same thing from other witnesses and are put with it unmeasured: neither
    occurs on the piano systems."""
    doubts = [Doubt(DIFFER, "a", measure=4, confidence=0.2, reread_differs=True),
              Doubt(missing_bars.KIND, "the file holds 4 bars, the page shows 6"),
              Doubt(transcribe.BAR_COUNT, "6 bars the page has and the recognition does not"),
              Doubt(transcribe.PAGE_FAILED, "nothing read", page=2),
              Doubt(missing_bars.KIND, "a bar fell here", measure=3)]
    assert review.order(doubts) == [1, 2, 3, 4, 0]


def test_a_missing_bar_that_was_put_in_is_a_record_and_not_first():
    doubts = [Doubt(DIFFER, "a", measure=4), Doubt(dropped_bars.KIND, "put in", measure=2, resolved="put in"),
              Doubt(missing_bars.KIND, "was short", resolved="put in")]
    assert review.order(doubts) == [0, 1, 2]


def test_any_other_open_doubt_with_no_bar_comes_after_the_bars_and_before_the_agreed_ones():
    """`cut-off-line` and the staves the engines could not match name no bar
    and were first in the sidecar.  All of them first: 68 / 122 / 192 on the
    fresh hundred against 78 / 137 / 199, and 56 / 103 / 156 against 74 / 121
    / 166 on the first, where none of the 18 files that carry one lacks a
    bar (on the fresh hundred 8 of 12 do, which is why this was measured
    twice).  A line the second engine did not check goes with them: 5 of 15
    such lines hold a wrong bar, 7 of 20 on the first hundred.  After every
    open bar they cost nothing, and they stand before the bars the checker
    half agrees with, which are right 71 times of 73."""
    doubts = [Doubt(extra_bars.CUT, "the top line is cut off"),
              Doubt(DIFFER, "the engines found 3 and 2 staves"),
              Doubt(two.NOT_CHECKED, "this line was not checked", measure=0),
              Doubt(DIFFER, "a", measure=4, checker_agrees=1),
              Doubt(DIFFER, "b", measure=5),
              Doubt(transcribe.TEXT, "titles", resolved="listed")]
    assert review.order(doubts) == [4, 0, 1, 2, 3, 5]


def test_words_are_last_even_when_they_are_open_and_on_a_bar():
    """`text` is listed, not checked: a lyric beside the staff says nothing
    of the notes.  570 such doubts are open and on a bar in the sidecars of
    the engraved sets; none on the piano systems."""
    doubts = [Doubt(transcribe.TEXT, "a lyric", measure=2), Doubt(DIFFER, "a", measure=4, checker_agrees=1),
              Doubt(transcribe.TEXT, "titles", resolved="listed"),
              Doubt(frame.KIND, "rewritten", measure=1, resolved="written as printed")]
    assert review.order(doubts) == [1, 3, 0, 2]


def test_doubts_that_tie_keep_the_order_of_the_bars_and_then_of_the_file():
    doubts = [Doubt(DIFFER, "a", measure=7), Doubt(DIFFER, "b", measure=2, staff=2),
              Doubt(DIFFER, "c", measure=2, staff=1), Doubt(DIFFER, "d", measure=5, confidence=0.5),
              Doubt(DIFFER, "e", measure=1, confidence=0.5),
              Doubt(extra_bars.CUT, "bottom"), Doubt(extra_bars.CUT, "top")]
    assert review.order(doubts) == [4, 3, 2, 1, 0, 5, 6]


def test_a_sidecar_s_doubts_are_ordered_as_they_are_read_from_the_file():
    """The server orders an old version's sidecar when it is asked for, so a
    doubt is a dictionary there, and one written before a mark existed has
    no such field."""
    doubts = [{"kind": "text", "detail": "", "measure": None, "resolved": "listed"},
              {"kind": DIFFER, "detail": "", "measure": 3, "resolved": "", "confidence": 0.4},
              {"kind": DIFFER, "detail": "", "measure": 1, "resolved": ""},
              {"kind": DIFFER, "detail": "", "measure": 2, "resolved": "", "reread_differs": True}]
    assert review.order(doubts) == [3, 1, 2, 0]


def test_the_kinds_the_order_names_are_the_kinds_the_readers_write():
    """`review` imports nothing of the readers, so that anything may import
    it; its names are held here against theirs."""
    assert review.MISSING == {missing_bars.KIND, transcribe.BAR_COUNT, transcribe.PAGE_FAILED,
                              rest_counts.UNREAD, rest_counts.DIFFERS}
    assert review.READ_TWO_WAYS == two.REREAD_DIFFERS
    assert review.LINE == two.NOT_CHECKED
    assert review.WORDS == transcribe.TEXT
    assert {rhythm.KIND, repeat_signs.UNREAD} & (review.MISSING | {review.LINE, review.WORDS}) == set()


def test_the_sidecar_says_the_order():
    """Until an app reads it the sidecar is the list a person works from, and
    its doubts stay in the order they were found (their indices are what a
    review and an offer are kept by).  The order to read them in is beside
    them."""
    from pathlib import Path

    doubts = [Doubt(transcribe.TEXT, "titles", resolved="listed"), Doubt(DIFFER, "a", measure=4)]
    result = transcribe.TranscribeResult(
        source="s", engine="e", musicxml=Path("a.musicxml"), report=Path("a.doubts.json"), preview=None,
        parts=[], measures=5, pages=[], doubts=doubts, warnings=[])
    said = result.as_dict()
    assert [d["kind"] for d in said["doubts"]] == [transcribe.TEXT, DIFFER]
    assert said["review_order"] == [1, 0]


def test_two_engines_review_order_is_the_same_order():
    doubts = [Doubt(transcribe.TEXT, "titles", resolved="listed"), Doubt(DIFFER, "a", measure=4)]
    assert two.review_order(doubts) == review.order(doubts) == [1, 0]


def test_a_bar_the_page_s_own_drawing_contradicts_comes_before_one_read_two_ways():
    """Engraved percussion in clean PDFs, 44 pieces with keys: of 259 wrong
    bars (a rest, a grace note or a roll that is not the key's counted too)
    the first five doubts of each piece name 98 with the contradicted bars
    first and 88 with them left in their groups, the first ten 156 and 149.
    Bars the file lacks still come before: they move every number after."""
    doubts = [Doubt(DIFFER, "a", measure=1, reread_differs=True, confidence=0.1),
              Doubt(DIFFER, "b", measure=2, drawing_differs=True, confidence=0.9),
              Doubt(missing_bars.KIND, "c", measure=9),
              Doubt(DIFFER, "d", measure=3, drawing_differs=True, resolved="taken")]
    assert review.order(doubts) == [2, 1, 0, 3]


def test_a_doubt_keeps_its_number_when_it_is_answered():
    """A person says "doubt 2", and it has to be the same one tomorrow."""
    report = {"doubts": [{"kind": "text", "detail": "titles", "resolved": "listed"},
                         {"kind": DIFFER, "detail": "a", "measure": 3, "resolved": "", "confidence": 0.9},
                         {"kind": DIFFER, "detail": "b", "measure": 1, "resolved": "", "confidence": 0.2}]}
    assert [d["no"] for d in review.numbered(report)["doubts"]] == [3, 2, 1]
    report["doubts"][2]["resolved"] = "the other version was taken"
    assert [d["no"] for d in review.numbered(report)["doubts"]] == [3, 2, 1]
    assert review.numbered({}) == {}
