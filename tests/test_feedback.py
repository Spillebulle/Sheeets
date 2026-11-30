"""What a person said about a reading, held against the reading.

No engine and no server: the versions are built here, four quarter notes to a
bar, a bar written as its note names ("CDEF").  The point of every test is
which bars count as *truth* and which do not, because a key that claims a bar
nobody checked is worse than no key.
"""

from xml.etree import ElementTree as ET

from sheeets import feedback as f
from sheeets import notes


def version(*bars, parts=("P1",)):
    """A score whose every part holds `bars`; a bar is its quarter notes'
    names, "" an empty bar, and a lower-case name an x notehead."""
    out = ['<score-partwise><part-list>'
           + "".join(f'<score-part id="{p}"><part-name>{p}</part-name></score-part>'
                     for p in parts) + "</part-list>"]
    for part in parts:
        out.append(f'<part id="{part}">')
        for number, bar in enumerate(bars, start=1):
            out.append(f'<measure number="{number}">')
            if number == 1:
                out.append("<attributes><divisions>1</divisions><time><beats>4</beats>"
                           "<beat-type>4</beat-type></time><clef><sign>G</sign><line>2</line>"
                           "</clef></attributes>")
            for step in bar:
                head = "<notehead>x</notehead>" if step.islower() else ""
                out.append(f"<note><pitch><step>{step.upper()}</step><octave>4</octave></pitch>"
                           f"<duration>1</duration><type>quarter</type>{head}</note>")
            out.append("</measure>")
        out.append("</part>")
    return ET.ElementTree(ET.fromstring("".join(out) + "</score-partwise>"))


def whole(state="proofread"):
    return {"part": None, "first": None, "last": None, "state": state}


def bars(first, last, part="P1", state="proofread"):
    return {"part": part, "first": first, "last": last, "state": state}


def doubt(measure, kind="engines-differ", part="P1", **more):
    return {"kind": kind, "detail": "", "part": part, "staff": 1, "measure": measure,
            "number": str(measure + 1), "suggestions": [], "resolved": "", **more}


# ------------------------------------------------------------------ the diff


def test_a_corrected_bar_is_the_only_change_between_two_versions():
    found = f.diff(version("CDEF", "GGGG", "CCCC"), version("CDEF", "GAGG", "CCCC"))
    assert [(c.part, c.old, c.new, c.what) for c in found.changes] == [("P1", 1, 1, ["notes"])]
    assert found.changes[0].was == "G4@0+1 G4@1+1 G4@2+1 G4@3+1"
    assert found.changes[0].now == "G4@0+1 A4@1+1 G4@2+1 G4@3+1"


def test_a_bar_put_in_does_not_make_every_later_bar_a_change():
    """The reason the diff lines bars up instead of pairing them by index: a
    corrected file with one bar more would otherwise call the rest of the
    piece wrong, and every one of those bars a "wrong bar with no doubt"."""
    found = f.diff(version("CDEF", "GGGG", "CCCC"), version("CDEF", "AAAA", "GGGG", "CCCC"))
    assert [(c.old, c.new, c.what) for c in found.changes] == [(None, 1, ["bar"])]
    assert found.changed() == {("P1", 1)}


def test_a_notehead_changed_to_a_cross_is_a_change_and_is_not_called_notes():
    """A percussionist's commonest correction.  `notes.compare` leaves heads
    out on purpose, so the diff has to say it or the correction is invisible."""
    found = f.diff(version("CDEF"), version("CdEF"))
    assert [c.what for c in found.changes] == [["noteheads"]]


def test_two_versions_that_are_the_same_have_no_changes():
    assert f.diff(version("CDEF", "GGGG"), version("CDEF", "GGGG")).changes == []


# ------------------------------------------------------- which bars are truth


def test_a_bar_nobody_marked_and_nobody_changed_is_not_truth():
    known = f.truth([f.Said(version("CDEF", "GGGG")),
                     f.Said(version("CDEF", "GAGG"), made="edited")])
    assert known.right == {("P1", 1): f.CHANGED}


def test_a_range_marked_proofread_is_truth_for_exactly_its_bars():
    known = f.truth([f.Said(version("CDEF", "GGGG", "CCCC"), statements=[bars(0, 1)])])
    assert known.right == {("P1", 0): f.MARKED, ("P1", 1): f.MARKED}


def test_a_bar_remarked_wrong_stays_wrong_inside_a_proofread_range():
    """"Everything up to here is right" is pressed after the wrong bars on the
    way were flagged: the range must not turn a flagged bar into truth."""
    said = f.Said(version("CDEF", "GGGG", "CCCC"), statements=[whole()],
                  remarks=[{"kind": "wrong", "part": "P1", "measure": 1}])
    known = f.truth([said])
    assert set(known.right) == {("P1", 0), ("P1", 2)}
    assert known.wrong == {("P1", 1): "remarked wrong"}


def test_a_wrong_bar_becomes_truth_when_a_person_rewrites_it():
    reading = f.Said(version("CDEF", "GGGG"), statements=[whole()],
                     remarks=[{"kind": "wrong", "part": "P1", "measure": 1}])
    fixed = f.Said(version("CDEF", "GAGG"), made="edited")
    known = f.truth([reading, fixed])
    assert known.right == {("P1", 0): f.MARKED, ("P1", 1): f.CHANGED}
    assert known.wrong == {}


def test_a_proofread_mark_follows_its_bar_when_a_bar_is_put_in_before_it():
    reading = f.Said(version("CDEF", "GGGG"), statements=[bars(1, 1)])
    fixed = f.Said(version("CDEF", "AAAA", "GGGG"), made="edited")
    assert f.truth([reading, fixed]).right == {("P1", 1): f.CHANGED, ("P1", 2): f.MARKED}


def test_a_doubt_answered_right_vouches_for_its_bar_and_wrong_does_not():
    said = f.Said(version("CDEF", "GGGG", "CCCC"), doubts=[doubt(0), doubt(1), doubt(2)],
                  reviews={0: "right", 1: "suggestion", 2: "unclear"})
    known = f.truth([said])
    assert known.right == {("P1", 0): f.VERDICT}
    assert known.wrong == {("P1", 1): "doubt answered suggestion"}
    assert known.unclear == {("P1", 2)}


def test_taking_a_mark_back_takes_only_marked_bars_back():
    said = f.Said(version("CDEF", "GGGG"), statements=[whole(), bars(1, 1, state="not")])
    assert f.truth([said]).right == {("P1", 0): f.MARKED}


def test_an_offer_taken_is_a_persons_statement_about_that_bar():
    known = f.truth([f.Said(version("CDEF", "GGGG")),
                     f.Said(version("CDEF", "GAGG"), made="taken")])
    assert known.right == {("P1", 1): f.TAKEN}


# ------------------------------------------------------------------ the score


def test_a_reading_is_scored_only_on_the_bars_a_person_vouched_for():
    """Bar 3 of the reading is wrong too, and nobody looked at it: it is in no
    figure.  A partial key gives a partial accuracy, never a guessed one."""
    reading, key = version("CDEF", "GGGG", "CCCC"), version("CDEF", "GAGG", "DDDD")
    known = f.truth([f.Said(reading), f.Said(key, made="edited", statements=[bars(0, 1)])])
    # the third bar differs, so it is "changed" -- take that out to make the point
    known.right.pop(("P1", 2))
    found = f.score(reading, key, known)
    assert (found.staff_bars, found.staff_bars_right) == (2, 1)
    assert (found.tally.exact, found.tally.truth) == (7, 8)


def test_the_score_agrees_with_notes_compare_when_the_whole_key_is_proofread():
    reading, key = version("CDEF", "GGGG", "CCCC"), version("CDEF", "GAGG", "CCCD")
    known = f.truth([f.Said(reading), f.Said(key, made="edited", statements=[whole()])])
    found = f.score(reading, key, known)
    want = notes.compare(notes.staves(key), notes.staves(reading)).total
    assert (found.tally.exact, found.tally.truth, found.tally.read) == \
        (want.exact, want.truth, want.read)


def test_a_cross_read_as_a_plain_head_makes_the_bar_wrong_and_no_note_wrong():
    """Asked for by the owner's use, 2026-11-30: a percussion part is corrected
    mostly in its heads and rolls.  The note counts stay `notes.compare`'s, so
    they remain comparable with the benchmarks; the bar is wrong all the same,
    and a doubt on it is a doubt on a wrong bar."""
    reading, key = version("CDEF", "GGGG"), version("CDEF", "GgGG")
    known = f.truth([f.Said(reading), f.Said(key, made="edited", statements=[whole()])])
    found = f.score(reading, key, known, doubts=[doubt(1, kind="notehead-differs")])
    assert (found.tally.exact, found.tally.truth) == (8, 8)
    assert (found.staff_bars_right, found.staff_bars_as_printed) == (2, 1)
    assert (found.heads_differ, found.heads_printed, found.heads_printed_right) == (1, 1, 0)
    assert [(w["number"], w["what"]) for w in found.wrong_bars] == [("2", ["noteheads"])]
    assert found.kinds["notehead-differs"].on_wrong == 1
    assert "noteheads: 0 right of 1" in f.report("piece", found)


def test_a_cross_the_reading_has_is_counted_right_and_a_wrong_note_says_notes():
    reading, key = version("CDEF", "GgGA"), version("CDEF", "GgGG")
    known = f.truth([f.Said(reading), f.Said(key, made="edited", statements=[whole()])])
    found = f.score(reading, key, known)
    assert (found.heads_differ, found.heads_printed, found.heads_printed_right) == (0, 1, 1)
    assert [w["what"] for w in found.wrong_bars] == [["notes"]]


def test_a_wrong_bar_that_no_doubt_names_is_counted_as_the_dangerous_kind():
    reading, key = version("CDEF", "GGGG", "CCCC"), version("CDEF", "GAGG", "CCCD")
    known = f.truth([f.Said(reading), f.Said(key, made="edited", statements=[whole()])])
    found = f.score(reading, key, known, doubts=[doubt(1), doubt(0)])
    assert len(found.wrong_bars) == 2 and found.wrong_no_doubt == 1
    assert [w["number"] for w in found.wrong_bars if not w["doubts"]] == ["3"]


def test_a_wrong_bar_named_only_by_a_record_of_a_change_has_no_open_doubt():
    reading, key = version("CDEF", "GGGG"), version("CDEF", "GAGG")
    known = f.truth([f.Said(reading), f.Said(key, made="edited", statements=[whole()])])
    found = f.score(reading, key, known,
                    doubts=[doubt(1, "written-as-printed", resolved="rewritten")])
    assert (found.wrong_no_doubt, found.wrong_no_open_doubt) == (0, 1)


def test_each_doubt_kind_gets_its_record_against_the_key():
    reading, key = version("CDEF", "GGGG", "CCCC", "DDDD"), version("CDEF", "GAGG", "CCCC",
                                                                    "DDDD")
    known = f.truth([f.Said(reading), f.Said(key, made="edited", statements=[bars(0, 2)])])
    listed = [doubt(0), doubt(1), doubt(1, "bar-length"), doubt(3),
              {"kind": "text", "detail": "", "part": None, "measure": None, "resolved": "listed"}]
    found = f.score(reading, key, known, listed, reviews={0: "right", 1: "suggestion"})
    differ = found.kinds["engines-differ"]
    assert (differ.doubts, differ.on_wrong, differ.on_right, differ.outside) == (3, 1, 1, 1)
    assert differ.precision == 0.5 and dict(differ.answers) == {"right": 1, "suggestion": 1}
    assert found.kinds["bar-length"].precision == 1.0
    assert found.kinds["text"].no_bar == 1 and found.kinds["text"].precision is None


def test_a_bar_known_only_from_a_doubts_answer_is_in_no_accuracy():
    """Bars with doubts are the bars the reading already suspected: counting
    them as a sample of the page would make every reading look worse than it
    is.  They count for the doubt's record and for nothing else."""
    reading = version("CDEF", "GGGG")
    known = f.truth([f.Said(reading, doubts=[doubt(0)], reviews={0: "right"})])
    found = f.score(reading, reading, known, [doubt(0)], {0: "right"})
    assert found.staff_bars == 0 and found.tally.truth == 0
    assert found.kinds["engines-differ"].on_right == 1
    assert "no accuracy" in f.report("piece", found)


def test_a_bar_called_wrong_and_never_put_right_counts_against_its_doubt():
    reading = version("CDEF", "GGGG")
    known = f.truth([f.Said(reading, doubts=[doubt(1)], reviews={0: "wrong"})])
    found = f.score(reading, reading, known, [doubt(1)], {0: "wrong"})
    assert found.known_wrong_uncorrected == 1
    assert found.kinds["engines-differ"].on_wrong == 1


def test_a_bar_the_reading_lacks_is_missing_and_one_it_invented_is_extra():
    reading, key = version("CDEF", "GGGG", "AAAA", "CCCC"), version("CDEF", "GGGG", "CCCC")
    known = f.truth([f.Said(reading), f.Said(key, made="edited", statements=[whole()])])
    assert f.score(reading, key, known).bars_extra == 1
    reading, key = version("CDEF", "CCCC"), version("CDEF", "GGGG", "CCCC")
    known = f.truth([f.Said(reading), f.Said(key, made="edited", statements=[whole()])])
    assert f.score(reading, key, known).bars_missing == 1


def test_the_key_is_the_version_a_person_went_through_most():
    reading = f.Said(version("CDEF", "GGGG"), doubts=[doubt(0)], reviews={0: "right"})
    fixed = f.Said(version("CDEF", "GAGG"), made="edited", statements=[whole()])
    assert f.best_key({"r": ([reading], 1.0), "k": ([reading, fixed], 2.0)}) == "k"
    assert f.best_key({"r": ([f.Said(version("CDEF"))], 1.0)}) is None


def test_the_report_says_what_was_proofread_and_what_no_doubt_named():
    reading, key = version("CDEF", "GGGG"), version("CDEF", "GAGG")
    known = f.truth([f.Said(reading), f.Said(key, made="edited", statements=[whole()])])
    text = f.report("Snare part", f.score(reading, key, known, [doubt(0)]))
    assert "notes: 7 right of 8 in the proofread bars" in text
    assert "wrong bars with no doubt at all: 1 of 1" in text
    assert "engines-differ" in text
