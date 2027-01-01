"""Transcribing a whole score: joining pages part by part, and saying what is
doubtful instead of quietly mending it.  No engine is needed for any of this —
the recogniser here is a stand-in that hands back documents written in the
test."""

import json
from pathlib import Path
from xml.etree import ElementTree as ET

import numpy as np
import pytest
from PIL import Image

from sheeets import notes, transcribe as tr
from tests.test_notes import note, score


def page(*parts, key=0, clef=("G", 2), time=(4, 4), divisions=4, staves=1):
    attributes = (f"<key><fifths>{key}</fifths></key>"
                  + (f"<time><beats>{time[0]}</beats><beat-type>{time[1]}</beat-type></time>"
                     if time else "")
                  + (f"<staves>{staves}</staves>" if staves > 1 else "")
                  + f"<clef><sign>{clef[0]}</sign><line>{clef[1]}</line></clef>")
    return score(*parts, divisions=divisions, attributes=attributes)


BAR = note("C") + note("D") + note("E") + note("F")


def test_pages_are_joined_part_by_part_and_numbered_through():
    one = page([BAR, BAR], [BAR, BAR])
    two = page([BAR], [BAR], time=None)
    doubts = []
    tree, spans = tr.join_pages([(1, one), (2, two)], doubts)
    parts = tree.getroot().findall("part")
    assert [len(p.findall("measure")) for p in parts] == [3, 3]
    assert [m.get("number") for m in parts[1].findall("measure")] == ["1", "2", "3"]
    assert [(s.page, s.first_measure, s.measures) for s in spans] == [(1, 0, 2), (2, 2, 1)]
    assert not doubts


def test_the_clef_each_page_restates_is_not_a_clef_change():
    """Every page is its own document and begins by declaring its clef and key.
    Joined, that is a change to the same clef at the top of every page, and a
    notation program draws it."""
    tree, _ = tr.join_pages([(1, page([BAR])), (2, page([BAR], time=None))], [])
    part = tree.getroot().find("part")
    assert len(list(part.iter("clef"))) == 1
    assert len(list(part.iter("key"))) == 1


def test_a_real_change_of_key_at_a_page_turn_comes_through():
    tree, _ = tr.join_pages([(1, page([BAR])), (2, page([BAR], key=2, time=None))], [])
    assert [k.findtext("fifths") for k in tree.getroot().iter("key")] == ["0", "2"]


def test_the_page_turn_is_kept_so_the_output_can_be_put_beside_the_scan():
    tree, _ = tr.join_pages([(1, page([BAR])), (2, page([BAR], time=None))], [])
    second = tree.getroot().find("part").findall("measure")[1]
    assert second.find("print").get("new-page") == "yes"


def test_pages_with_different_divisions_keep_their_note_lengths():
    """Each page declares its own `divisions`, and a duration means nothing
    without it: appended as written, every quarter on page two of this would
    become a half."""
    one = page([note("C", duration=4) + note("D", duration=12)], divisions=4)
    two = page([note("C", duration=2) + note("D", duration=6)], divisions=2, time=None)
    tree, _ = tr.join_pages([(1, one), (2, two)], [])
    bars = notes.staves(tree)[0].bars
    assert [e.duration for e in bars[0].notes] == [e.duration for e in bars[1].notes] == [1, 3]


def test_a_part_that_divides_on_a_later_page_keeps_both_its_staves():
    """A percussion part opened on one staff and printed two on pages 2, 3 and
    5: the first page decided, and the lower staff, its tom-toms, cymbal and
    bass drum, was left out of the file (2027-01-01)."""
    low = note("G", octave=3, duration=16)
    pages = lambda: [(1, page([BAR, BAR])),  # noqa: E731
                     (2, page([BAR], [low], clef=("F", 4), time=None)),
                     (3, page([BAR], time=None))]
    doubts = []
    tree, spans = tr.join_pages(pages(), doubts, widen=True)
    upper, lower = notes.staves(tree)
    assert [len(b.notes) for b in lower.bars] == [0, 0, 1, 0]
    assert [len(b.notes) for b in upper.bars] == [4] * 4
    assert [s.parts for s in spans] == [1, 2, 1]
    part = tree.getroot().findall("part")[1]
    assert part.findtext("measure/attributes/clef/sign") == "F"
    assert part.findtext("measure/attributes/time/beats") == "4"
    assert [(d.kind, d.page) for d in doubts] == [(tr.PARTS_CHANGED, 2)]
    assert "rest(s) on the pages" in doubts[0].detail
    # without it, as the second engine's file is joined: left out, and said
    doubts = []
    tree, _ = tr.join_pages(pages(), doubts)
    assert len(tree.getroot().findall("part")) == 1 and "not in the reading" in doubts[0].detail


def test_a_staff_a_later_page_adds_with_no_note_on_it_is_no_part():
    rest = '<note><rest measure="yes"/><duration>16</duration><voice>1</voice></note>'
    tree, _ = tr.join_pages([(1, page([BAR])), (2, page([BAR], [rest], time=None))], [],
                            widen=True)
    assert len(tree.getroot().findall("part")) == 1


def test_a_page_with_a_part_missing_keeps_the_other_parts_lined_up():
    """A bar is a column through the system.  If the page that lost a staff
    simply had its measures appended, the part it lost would be a page short
    and every bar after it would sit against the wrong bar of the others."""
    one = page([BAR], [BAR])
    two = page([BAR, BAR], time=None)
    three = page([BAR], [note("G", duration=16)], time=None)
    doubts = []
    tree, _ = tr.join_pages([(1, one), (2, two), (3, three)], doubts)
    lower = notes.staves(tree)[1].bars
    assert len(lower) == 4
    assert [len(b.notes) for b in lower] == [4, 0, 0, 1]
    assert [d.kind for d in doubts] == [tr.PARTS_CHANGED]
    assert doubts[0].page == 2


def test_a_bar_that_does_not_add_up_is_reported_and_left_exactly_as_read():
    short = note("C") + note("D") + note("E")
    tree, spans = tr.join_pages([(1, page([BAR, short, BAR]))], [])
    before = ET.tostring(tree.getroot())
    doubts = tr.arithmetic_doubts(tree, spans)
    assert ET.tostring(tree.getroot()) == before
    assert [(d.kind, d.measure, d.page) for d in doubts] == [(tr.BAR_LENGTH, 1, 1)]
    assert doubts[0].suggestions, "what a repair would do is offered, not done"


def test_a_pickup_bar_is_not_a_bar_that_does_not_add_up():
    tree, spans = tr.join_pages([(1, page([note("G"), BAR, BAR]))], [])
    tree.getroot().find("part").find("measure").set("implicit", "yes")
    assert tr.arithmetic_doubts(tree, spans) == []


def test_every_part_of_a_score_is_checked_not_only_the_first():
    short = note("C") + note("D")
    tree, spans = tr.join_pages([(1, page([BAR, BAR], [BAR, short]))], [])
    doubts = tr.arithmetic_doubts(tree, spans)
    assert [(d.part, d.measure) for d in doubts] == [("P2", 1)]


def _systems(keys, bars_each=2):
    """One part, one system per entry of `keys`, each restating its key the
    way an engine does when it reads a different one."""
    measures = []
    current = None
    for system, key in enumerate(keys):
        for n in range(bars_each):
            head = ""
            if n == 0 and system > 0:
                head += '<print new-system="yes"/>'
            if n == 0 and key != current:
                head += f"<attributes><key><fifths>{key}</fifths></key></attributes>"
                current = key
            measures.append(head + BAR)
    tree = score(measures)
    return tree


def test_a_key_that_lasts_one_system_and_changes_back_is_named():
    """The key signature is printed at the head of every system, so it is read
    independently a dozen times a page.  A misreading lasts exactly one system;
    every note on that line is then a semitone out and every bar adds up."""
    tree = _systems([2, 2, 1, 2, 2])
    spans = [tr.PageRead(page=1, first_measure=0, measures=10, parts=1)]
    doubts = tr.signature_doubts(tree, spans)
    assert [(d.kind, d.measure) for d in doubts] == [(tr.SIGNATURE, 4)]


def test_a_key_change_that_stays_changed_is_music():
    tree = _systems([2, 2, 1, 1, 1])
    spans = [tr.PageRead(page=1, first_measure=0, measures=10, parts=1)]
    assert tr.signature_doubts(tree, spans) == []


def test_a_key_first_seen_at_the_head_of_a_system_puts_the_line_before_in_doubt():
    """Measured on the benchmark's `changes` case: the page changes from two
    sharps to two flats at bar 17, mid-line, beside a change of metre.  The
    engine read the metre there and the key only at bar 19, where the next
    system prints it again.  Bars 17 and 18 came back a semitone out and
    adding up."""
    tree = _systems([2, 2, -2, -2], bars_each=3)
    measures = tree.getroot().find("part").findall("measure")
    ET.SubElement(ET.SubElement(measures[4], "attributes"), "time")
    spans = [tr.PageRead(page=1, first_measure=0, measures=12, parts=1)]
    doubts = tr.late_key_doubts(tree, spans)
    assert [(d.kind, d.measure) for d in doubts] == [(tr.KEY_LATE, 4), (tr.KEY_LATE, 5)]
    assert tr.signature_doubts(tree, spans) == []


def test_with_no_change_of_metre_to_point_at_the_line_before_is_doubted_once():
    """One question, one doubt.  The first real part through this had no
    change of metre on the line and came back with eighteen, a bar each."""
    tree = _systems([2, -2, -2], bars_each=3)
    spans = [tr.PageRead(page=1, first_measure=0, measures=9, parts=1)]
    doubts = tr.late_key_doubts(tree, spans)
    assert [d.measure for d in doubts] == [0]
    assert "to bar 3" in doubts[0].detail


def test_a_part_that_prints_no_key_starts_in_no_key():
    """A publisher's timpani part: no signature on system 1, a flat read off
    system 2, nothing again on system 3.  That is a key lasting one system,
    and with no starting value it was reported as a late change of key on
    every bar of the line instead."""
    tree = _systems([None, -1, 0, 0])
    spans = [tr.PageRead(page=1, first_measure=0, measures=8, parts=1)]
    assert [(d.kind, d.measure) for d in tr.signature_doubts(tree, spans)] == [(tr.SIGNATURE, 2)]
    assert tr.late_key_doubts(tree, spans) == []


def test_a_key_read_where_it_changes_is_not_a_late_one_and_a_flicker_is_not_both():
    tree = _systems([2, 2, 1, 2, 2])
    spans = [tr.PageRead(page=1, first_measure=0, measures=10, parts=1)]
    assert tr.late_key_doubts(tree, spans) == []
    # a change read mid-line, with the next system merely carrying it on
    mid = score([BAR, '<attributes><key><fifths>-2</fifths></key></attributes>' + BAR,
                 '<print new-system="yes"/>' + BAR, BAR])
    assert tr.late_key_doubts(mid, spans) == []


def test_words_nothing_checked_are_said_and_an_imprint_sung_as_lyrics_points_at_its_bar():
    """The first real part through this: composer "Mikhail Gum", "5] (tr)"
    over bar 51, and the publisher's imprint from the foot of the page as
    three syllables of lyric under the last system.  Nothing is deleted —
    `retype` deletes the lyric, and here that is the person's call."""
    sung = ("<note><pitch><step>C</step><octave>4</octave></pitch><duration>16</duration>"
            "<lyric><text>VERLAG</text></lyric></note>")
    odd = "<direction><direction-type><words>5] (tr)</words></direction-type></direction>"
    fine = "<direction><direction-type><words>Presto</words></direction-type></direction>"
    tree = score([fine + BAR, odd + BAR, sung])
    ET.SubElement(tree.getroot(), "movement-title").text = "Overture"
    spans = [tr.PageRead(page=1, first_measure=0, measures=3, parts=1)]
    doubts = tr.text_doubts(tree, spans)
    assert [(d.measure, bool(d.resolved)) for d in doubts] == [(1, False), (2, False), (None, True)]
    assert "VERLAG" in doubts[1].detail and "title: Overture" in doubts[2].detail
    assert len(list(tree.getroot().iter("lyric"))) == 1


HALF = note("C") + note("D")


def test_a_time_signature_none_of_its_bars_agree_with_is_the_thing_that_is_wrong():
    """Measured on a photograph in the fleet: 92 bars against 4/4, 8 that long
    and 38 exactly half.  The page is in 2/4.  Reported bar by bar that is a
    list of eighty bars to check, which is no list at all."""
    tree, spans = tr.join_pages([(1, page([HALF] * 9 + [BAR], [HALF] * 10))], [])
    doubts = tr.metre_doubts(tree, spans)
    assert [(d.kind, d.measure, bool(d.resolved)) for d in doubts] == [(tr.METRE, 0, True)]
    for part in tree.getroot().findall("part"):
        time = part.find("measure/attributes/time")
        assert (time.findtext("beats"), time.findtext("beat-type")) == ("2", "4")
    # and what is left to check is the one bar that really is the odd one out
    assert [(d.part, d.measure) for d in tr.arithmetic_doubts(tree, spans)] == [("P1", 9)]


def test_a_few_bars_that_do_not_add_up_do_not_change_the_time_signature():
    tree, spans = tr.join_pages([(1, page([BAR] * 7 + [HALF] * 3))], [])
    assert tr.metre_doubts(tree, spans) == []


def test_bars_of_a_length_nobody_writes_are_a_failed_reading_not_a_metre():
    """A drum-kit part in the fleet came back with 53 of 68 bars lasting five
    sixteenths.  That is not a time signature to correct to."""
    odd = note("C", duration=4) + note("D", duration=1)
    tree, spans = tr.join_pages([(1, page([odd] * 10))], [])
    before = ET.tostring(tree.getroot())
    doubts = tr.metre_doubts(tree, spans)
    assert [(d.kind, d.resolved) for d in doubts] == [(tr.METRE, "")]
    assert ET.tostring(tree.getroot()) == before


def test_a_page_with_no_time_signature_read_says_so():
    tree, spans = tr.join_pages([(1, page([HALF] * 10, time=None))], [])
    doubts = tr.metre_doubts(tree, spans)
    assert "no time signature was read" in doubts[0].detail
    assert tree.getroot().find("part/measure/attributes/time/beats").text == "2"


def test_empty_bars_do_not_vote_on_the_metre():
    rest = note(bar_rest=True, duration=16)
    tree, spans = tr.join_pages([(1, page([rest] * 30 + [HALF] * 9))], [])
    assert [d.kind for d in tr.metre_doubts(tree, spans)] == [tr.METRE]


def test_two_readings_that_differ_in_one_note_point_at_that_bar():
    """The check arithmetic cannot make: both bars add up."""
    main = page([BAR, BAR, BAR])
    other = page([BAR, note("C") + note("D") + note("E") + note("G"), BAR])
    doubts, compared, agreed = tr.disagreements(main, other, page=3, label="x1.25")
    assert (compared, agreed) == (3, 2)
    assert [(d.kind, d.measure, d.page, d.staff) for d in doubts] == [
        (tr.READINGS_DISAGREE, 1, 3, 1)]
    assert "F4" in doubts[0].detail and "G4" in doubts[0].detail


def test_two_readings_that_agree_raise_nothing():
    doubts, compared, agreed = tr.disagreements(page([BAR, BAR]), page([BAR, BAR]),
                                                page=1, label="x1.25")
    assert doubts == [] and compared == agreed == 2


class Canned:
    """A recogniser that returns documents written in the test, by page."""

    name = "canned"

    def __init__(self, pages):
        self.pages = pages
        self.calls = []

    def available(self):
        return True

    def recognize_page(self, image: Path, out_dir: Path) -> Path:
        out_dir.mkdir(parents=True, exist_ok=True)
        self.calls.append(Path(image).stem)
        stem = Path(image).stem
        # a page turned level is the same page (the first of two engines reads it so)
        # and so is a page with lines drawn round a one-line staff
        if stem not in self.pages and stem.endswith("-oneline"):
            stem = stem[: -len("-oneline")]
        if stem not in self.pages and stem.endswith("-deskew"):
            stem = stem[: -len("-deskew")]
        tree = self.pages[stem]
        if tree is None:
            raise RuntimeError("the engine gave up")
        path = out_dir / f"{Path(image).stem}.musicxml"
        tree.write(path, encoding="UTF-8", xml_declaration=True)
        return path


@pytest.fixture
def two_pages(tmp_path):
    folder = tmp_path / "scan"
    folder.mkdir()
    for name in ("a.png", "b.png"):
        Image.fromarray(np.full((120, 90), 255, dtype="uint8")).save(folder / name)
    return folder


def test_a_scan_becomes_one_musicxml_and_a_file_of_doubts(two_pages, tmp_path):
    short = note("C") + note("D") + note("E")
    engine = Canned({"page001": page([BAR, short]), "page002": page([BAR], time=None)})
    result = tr.transcribe(two_pages, tmp_path / "out.musicxml", engine=engine,
                           workdir=tmp_path / "work", preview=False, readings=["plain"])
    assert result.measures == 3 and len(result.pages) == 2
    written = ET.parse(result.musicxml)
    assert len(written.getroot().find("part").findall("measure")) == 3
    report = json.loads(result.report.read_text(encoding="utf-8"))
    assert report["bars_to_check"] == 1
    assert [(d["kind"], d["measure"], d["number"], d["page"]) for d in report["doubts"]] == [
        ("bar-length", 1, "2", 1)]
    # and the short bar is still short in the file: as read, not as repaired
    assert len(notes.staves(written)[0].bars[1].notes) == 3


def test_a_page_the_engine_could_not_read_is_named_and_the_rest_is_kept(two_pages, tmp_path):
    engine = Canned({"page001": None, "page002": page([BAR])})
    result = tr.transcribe(two_pages, tmp_path / "out.musicxml", engine=engine,
                           workdir=tmp_path / "work", preview=False, readings=["plain"])
    assert result.measures == 1
    assert [(d.kind, d.page) for d in result.doubts] == [(tr.PAGE_FAILED, 1)]


def test_a_second_reading_is_made_of_every_page_and_compared(two_pages, tmp_path):
    wrong = note("C") + note("D") + note("E") + note("A")
    engine = Canned({
        "page001": page([BAR, BAR]), "page001-large": page([BAR, wrong]),
        "page002": page([BAR], time=None), "page002-large": page([BAR], time=None),
    })
    result = tr.transcribe(two_pages, tmp_path / "out.musicxml", engine=engine,
                           workdir=tmp_path / "work", preview=False, readings=["plain", "large"])
    assert sorted(engine.calls) == ["page001", "page001-large", "page002", "page002-large"]
    assert (result.compared, result.agreed) == (3, 2)
    assert [(d.kind, d.measure) for d in result.doubts] == [(tr.READINGS_DISAGREE, 1)]
    assert result.flagged_bars() == {(0, 1)}


SHORT = note("C") + note("D") + note("E")
OTHER = note("C") + note("D") + note("E") + note("A")


def _joined(*measures):
    tree, spans = tr.join_pages([(1, page(list(measures)))], [])
    return tree, spans


def _bars(tree):
    return [[e.pitch for e in bar.notes] for bar in notes.staves(tree)[0].bars]


def test_a_bar_that_cannot_be_right_is_taken_from_a_reading_that_can():
    main, spans = _joined(BAR, SHORT, BAR)
    other, _ = _joined(BAR, OTHER, BAR)
    doubts = []
    assert tr.combine(main, spans, {"x1.25": (other, {1})}, doubts) == 1
    assert _bars(main)[1] == ["C4", "D4", "E4", "A4"]
    assert [(d.kind, d.measure, bool(d.resolved)) for d in doubts] == [
        (tr.READINGS_DISAGREE, 1, True)]
    assert [m.get("number") for m in main.getroot().find("part")] == ["1", "2", "3"]


def test_two_readings_that_both_add_up_are_not_a_majority():
    """One of them is wrong and nothing says which.  The main reading stays
    and the bar is a doubt; it is not a coin to toss."""
    main, spans = _joined(BAR, BAR, BAR)
    other, _ = _joined(BAR, OTHER, BAR)
    assert tr.combine(main, spans, {"x1.25": (other, {1})}, []) == 0
    assert _bars(main)[1] == ["C4", "D4", "E4", "F4"]


def test_two_readings_agreeing_against_the_main_one_outvote_it():
    main, spans = _joined(BAR, BAR, BAR)
    a, _ = _joined(BAR, OTHER, BAR)
    b, _ = _joined(BAR, OTHER, BAR)
    doubts = []
    assert tr.combine(main, spans, {"x1.25": (a, {1}), "x0.8": (b, {1})}, doubts) == 1
    assert _bars(main)[1] == ["C4", "D4", "E4", "A4"]


def test_a_reading_that_does_not_add_up_either_is_no_improvement():
    main, spans = _joined(BAR, SHORT, BAR)
    other, _ = _joined(BAR, note("C") + note("D"), BAR)
    assert tr.combine(main, spans, {"x1.25": (other, {1})}, []) == 0
    assert _bars(main)[1] == ["C4", "D4", "E4"]


def test_a_bar_is_not_swapped_across_a_difference_of_key():
    """A key signature belongs to the line.  A bar read under another key
    brings the wrong notes with it under the right names."""
    main, spans = _joined(BAR, SHORT, BAR)
    other, _ = _joined(BAR, OTHER, BAR)
    changed = other.getroot().find("part").findall("measure")[1]
    changed.insert(0, ET.fromstring("<attributes><key><fifths>3</fifths></key></attributes>"))
    assert tr.combine(main, spans, {"x1.25": (other, {1})}, []) == 0


def test_a_page_the_other_reading_counted_differently_is_left_alone():
    main, spans = _joined(BAR, SHORT, BAR)
    other, _ = _joined(BAR, OTHER, BAR)
    assert tr.combine(main, spans, {"x1.25": (other, set())}, []) == 0


def test_the_swap_keeps_the_page_break_the_main_reading_had():
    tree, spans = tr.join_pages([(1, page([BAR])), (2, page([SHORT, BAR], time=None))], [])
    other, _ = tr.join_pages([(1, page([BAR])), (2, page([OTHER, BAR], time=None))], [])
    assert tr.combine(tree, spans, {"x1.25": (other, {1, 2})}, []) == 1
    second = tree.getroot().find("part").findall("measure")[1]
    assert second.find("print").get("new-page") == "yes"
    assert len(second.findall("print")) == 1


def test_resolving_happens_in_a_whole_run_and_the_swapped_bar_stays_on_the_list(
        two_pages, tmp_path):
    engine = Canned({
        "page001": page([BAR, SHORT]), "page001-large": page([BAR, OTHER]),
        "page002": page([BAR], time=None), "page002-large": page([BAR], time=None),
    })
    result = tr.transcribe(two_pages, tmp_path / "out.musicxml", engine=engine,
                           workdir=tmp_path / "work", preview=False, readings=["plain", "large"])
    assert _bars(ET.parse(result.musicxml))[1] == ["C4", "D4", "E4", "A4"]
    assert not [d for d in result.doubts if d.kind == tr.BAR_LENGTH]
    assert result.flagged_bars() == {(0, 1)}
    kept = tr.transcribe(two_pages, tmp_path / "kept.musicxml", engine=engine,
                         workdir=tmp_path / "work2", preview=False, readings=["plain", "large"],
                         resolve=False)
    assert _bars(ET.parse(kept.musicxml))[1] == ["C4", "D4", "E4"]


def test_a_page_whose_main_reading_crashed_is_read_from_the_next_one(two_pages, tmp_path):
    """Measured on a photograph in the fleet: Audiveris died of a
    NullPointerException at 25 px a staff space and read the same page at 20
    and at 30.  The run had two readings of the page in hand and reported that
    the page could not be read."""
    engine = Canned({
        "page001": None, "page001-large": page([BAR, BAR]),
        "page002": page([BAR], time=None), "page002-large": page([BAR], time=None),
    })
    result = tr.transcribe(two_pages, tmp_path / "out.musicxml", engine=engine,
                           workdir=tmp_path / "work", preview=False,
                           readings=["plain", "large"])
    assert result.measures == 3
    assert not [d for d in result.doubts if d.kind == tr.PAGE_FAILED]
    assert any("large is the main reading" in line for line in result.warnings)


def _part_page_with_a_short_rest():
    """One system of a part: a bar, a multi-bar rest the engine read as 2, a
    bar; then a second system.  The page prints 10 over the rest."""
    rest = note(bar_rest=True, duration=16)
    marked = ("<attributes><measure-style><multiple-rest>2</multiple-rest>"
              "</measure-style></attributes>" + rest)
    return page([BAR, marked, rest, BAR, '<print new-system="yes"/>' + BAR])


def _numbers_printed_on_the_page(*_args, **_kwargs):
    from sheeets.barnum import SystemFacts

    facts = [SystemFacts(0, 0, number=1, rests=[10], rest_bars=[1], written=3),
             SystemFacts(0, 1, number=13, rests=[], rest_bars=[], written=1)]
    return facts, {(0, 0): 12}, [], []


def test_a_rehearsal_letter_read_off_the_page_goes_in_at_the_bar_it_is_printed_over(
        two_pages, tmp_path, monkeypatch):
    """The engine returns no rehearsal letters at all: set beside its scan the
    publisher's timpani part had lost all fifteen.  They are read off the page
    by shape, and with the rest counts corrected first all fifteen land on the
    bars the page numbers (C, D, E and F checked: 81, 105, 119, 153).  Here B
    is over the first bar after a ten-bar rest, so it is measure 12, not 3."""
    monkeypatch.setattr(tr, "_page_evidence", _numbers_printed_on_the_page)
    monkeypatch.setattr(tr, "_rehearsal_letters",
                        lambda *_a, **_k: {0: [(0, 0, "A"), (0, 2, "B"), (1, 0, "C")]})
    engine = Canned({"page001": _part_page_with_a_short_rest()})
    result = tr.transcribe(two_pages / "a.png", tmp_path / "out.musicxml", engine=engine,
                           workdir=tmp_path / "work", preview=False, readings=["plain"])
    measures = ET.parse(result.musicxml).getroot().find("part").findall("measure")
    found = {r.text: i for i, m in enumerate(measures) for r in m.iter("rehearsal")}
    assert found == {"A": 0, "B": 11, "C": 12}
    said = [d for d in result.doubts if d.kind == tr.MARKS]
    assert len(said) == 1 and said[0].resolved


def test_letters_that_would_share_a_bar_are_left_out_and_the_person_is_told_which(
        two_pages, tmp_path, monkeypatch):
    """A letter in the wrong bar is worse than none; the refusal is `retype`'s,
    unchanged.  What is new is that the letters are named in the doubt, so the
    question an app asks can be "where do A and B go?"."""
    monkeypatch.setattr(tr, "_page_evidence", _numbers_printed_on_the_page)
    monkeypatch.setattr(tr, "_rehearsal_letters",
                        lambda *_a, **_k: {0: [(0, 2, "A"), (0, 2, "B")]})
    engine = Canned({"page001": _part_page_with_a_short_rest()})
    result = tr.transcribe(two_pages / "a.png", tmp_path / "out.musicxml", engine=engine,
                           workdir=tmp_path / "work", preview=False, readings=["plain"])
    assert not list(ET.parse(result.musicxml).getroot().iter("rehearsal"))
    said = [d for d in result.doubts if d.kind == tr.MARKS]
    assert len(said) == 1 and not said[0].resolved and "A B" in said[0].detail


def test_a_part_is_made_to_agree_with_the_bar_numbers_it_prints(
        two_pages, tmp_path, monkeypatch):
    """The engine drops the tens digit off a rest count and nothing inside the
    file can notice.  The difference between two printed bar numbers can: on
    the publisher's timpani part it is the difference between 257 measures
    and 402."""
    monkeypatch.setattr(tr, "_page_evidence", _numbers_printed_on_the_page)
    engine = Canned({"page001": _part_page_with_a_short_rest()})
    result = tr.transcribe(two_pages / "a.png", tmp_path / "out.musicxml", engine=engine,
                           workdir=tmp_path / "work", preview=False, readings=["plain"])
    assert result.measures == 13
    changed = [d for d in result.doubts if d.kind == tr.BAR_COUNT]
    assert len(changed) == 1 and "the original prints 10" in changed[0].detail
    assert changed[0].resolved and changed[0].page == 1


def test_the_printed_numbers_are_left_out_when_asked(two_pages, tmp_path, monkeypatch):
    monkeypatch.setattr(tr, "_page_evidence", _numbers_printed_on_the_page)
    engine = Canned({"page001": _part_page_with_a_short_rest()})
    result = tr.transcribe(two_pages / "a.png", tmp_path / "out.musicxml", engine=engine,
                           workdir=tmp_path / "work", preview=False, readings=["plain"],
                           page_numbers=False)
    assert result.measures == 5


def test_a_score_is_not_given_one_parts_bar_numbers(tmp_path):
    """`reconcile` changes one part's measures, and a score's parts have to
    stay lined up bar for bar."""
    trees = {(0, "plain"): page([BAR], [BAR])}
    assert tr._page_evidence(None, [0], 300.0, trees, lambda line: None) is None


def test_one_image_is_one_page_not_the_folder_it_sits_in(two_pages, tmp_path):
    engine = Canned({"page001": page([BAR])})
    result = tr.transcribe(two_pages / "b.png", tmp_path / "out.musicxml", engine=engine,
                           workdir=tmp_path / "work", preview=False, readings=["plain"])
    assert len(result.pages) == 1


# ------------------------------------------------- one instrument, read as two


def _named(*parts):
    """A document of named parts.  Each part is (name, bars, divisions); a bar
    is the step of the note the engine read, or None for its filler."""
    listing = "".join(f'<score-part id="P{i}"><part-name>{name}</part-name></score-part>'
                      for i, (name, _, _) in enumerate(parts, 1))
    body = ""
    for i, (_, bars, divisions) in enumerate(parts, 1):
        measures = ""
        for n, bar in enumerate(bars, 1):
            head = (f"<attributes><divisions>{divisions}</divisions>"
                    "<time><beats>4</beats><beat-type>4</beat-type></time>"
                    "<clef><sign>F</sign><line>4</line></clef></attributes>" if n == 1 else "")
            if bar is None:
                measures += (f'<measure number="{n}">{head}<note><rest measure="yes"/>'
                             f"<duration>{4 * divisions}</duration></note></measure>")
            else:
                measures += (f'<measure number="{n}" width="200">{head}<note><pitch><step>{bar}'
                             f"</step><octave>3</octave></pitch><duration>{4 * divisions}"
                             "</duration><type>whole</type></note></measure>")
        body += f'<part id="P{i}">{measures}</part>'
    return ET.ElementTree(ET.fromstring(
        f'<score-partwise><part-list>{listing}</part-list>{body}</score-partwise>'))


def _steps(tree):
    part = tree.getroot().find("part")
    return [m.findtext("note/pitch/step") for m in part.findall("measure")]


def test_a_timpani_part_named_differently_on_its_first_line_is_one_part():
    """Measured on an engraved timpani part: "Timpani" on the first system and
    "Timp." on the rest came back as two parts, each with a whole-bar rest for
    the systems it was absent from.  The engine leaves `width` off those bars,
    and nowhere else."""
    tree = _named(("Timp.", [None, None, "D", "E"], 4), ("Timpani", ["C", "D", None, None], 4))
    joined = tr.join_one_instrument(tree)
    assert joined.done
    root = tree.getroot()
    assert len(root.findall("part")) == 1 and len(root.findall("part-list/score-part")) == 1
    assert root.findtext("part-list/score-part/part-name") == "Timpani"
    assert _steps(tree) == ["C", "D", "D", "E"]


def test_the_name_the_engine_makes_up_is_not_a_second_instrument():
    """A first system with no label comes back as "Voice"; measured on an
    engraved snare part whose later systems print "S. L."."""
    tree = _named(("S. L.", [None, "D"], 4), ("Voice", ["C", None], 4))
    assert tr.join_one_instrument(tree).done
    assert tree.getroot().findtext("part-list/score-part/part-name") == "S. L."


def test_a_part_taking_over_with_other_divisions_keeps_its_note_lengths():
    tree = _named(("Timp.", [None, "D"], 8), ("Timpani", ["C", None], 4))
    tr.join_one_instrument(tree)
    bars = tree.getroot().find("part").findall("measure")
    assert bars[1].findtext("attributes/divisions") == "8"
    assert bars[1].findtext("note/duration") == "32"


def test_two_different_instruments_taking_turns_are_left_alone_and_reported():
    """A page of stacked parts prints one staff a system too.  Joining a bass
    drum on to a snare drum would be an edit; it is a doubt instead."""
    tree = _named(("Snare Drum", ["C", None], 4), ("Bass Drum", [None, "D"], 4))
    joined = tr.join_one_instrument(tree)
    assert not joined.done and "Snare Drum" in joined.refused
    assert len(tree.getroot().findall("part")) == 2


def test_two_parts_playing_in_the_same_bar_are_not_one_instrument():
    tree = _named(("Timp.", ["C", "D"], 4), ("Timpani", ["C", None], 4))
    joined = tr.join_one_instrument(tree)
    assert not joined.done and not joined.refused


@pytest.mark.parametrize("a, b, same", [
    ("Timp.", "Timpani", True),
    ("B.D.", "Bass Drum", True),
    ("Voice", "Xylophone", True),
    ("", "Marimba", True),
    ("Fl.", "Ob.", False),
    ("Snare Drum", "Bass Drum", False),
    ("Vln. I", "Violin II", False),
    ("Vln. I", "Violin I", True),
])
def test_when_two_labels_name_the_same_instrument(a, b, same):
    assert tr._same_instrument(a, b) is same


# ------------------------------------------------- reading for drum notation


class CannedDrums(Canned):
    """An engine with a second setting, as Audiveris has for drum notation."""

    def __init__(self, pages, drum_pages):
        super().__init__(pages)
        self.drums = Canned(drum_pages)

    def drum_reader(self):
        return self.drums


def _perc():
    return page([BAR, BAR], clef=("percussion", 2))


def test_a_page_of_only_percussion_staves_is_read_again_for_drum_notation(two_pages, tmp_path):
    """Measured on engraved kit parts: 0 of 1,330 x-noteheads found with the
    engine as it comes, F1 0.48 over six parts; 0.90 with drum notation on."""
    drummed = page([BAR, BAR, BAR], clef=("percussion", 2))
    engine = CannedDrums({"page001": _perc(), "page002": _perc()},
                         {"page001": drummed, "page002": drummed})
    result = tr.transcribe(two_pages, tmp_path / "out.musicxml", engine=engine,
                           workdir=tmp_path / "work", preview=False, readings=["plain"])
    assert result.measures == 6
    assert len(engine.drums.calls) == 2
    assert [d.resolved for d in result.doubts if d.kind == tr.DRUMS] == [
        "read for drum notation"] * 2


def test_a_pitched_page_is_never_read_for_drum_notation(two_pages, tmp_path):
    """The same setting took a marimba part from 0.79 to 0.67."""
    engine = CannedDrums({"page001": page([BAR]), "page002": page([BAR], time=None)}, {})
    tr.transcribe(two_pages, tmp_path / "out.musicxml", engine=engine,
                  workdir=tmp_path / "work", preview=False, readings=["plain"])
    assert engine.drums.calls == []


def test_a_score_with_one_drum_staff_is_not_only_percussion():
    """A bound score has percussion among nineteen staves; the setting would
    be applied to the eighteen pitched ones too."""
    mixed = page([BAR], [BAR])
    first = mixed.getroot().findall("part")[0].find("measure")
    first.find("attributes/clef/sign").text = "percussion"
    assert not tr.only_percussion(mixed)
    assert tr.only_percussion(_perc())


def test_when_the_drum_reading_fails_the_ordinary_one_stands(two_pages, tmp_path):
    engine = CannedDrums({"page001": _perc(), "page002": _perc()},
                         {"page001": None, "page002": None})
    result = tr.transcribe(two_pages, tmp_path / "out.musicxml", engine=engine,
                           workdir=tmp_path / "work", preview=False, readings=["plain"])
    assert result.measures == 4
    assert any("ordinary reading stands" in w for w in result.warnings)


def test_copisteria_s_bars_and_rest_places_replace_the_page_s_barline_estimate():
    """On a part the barline estimate counts stems: 13 written bars for a
    5-bar system, so a printed bar number was refused and no rest could be
    placed.  Copisteria's detections say 5 and where its rests are; they are
    used only where they agree with the page about how many systems there are
    and how many rests each holds (2026-11-11)."""
    from sheeets.barnum import SystemFacts

    facts = [SystemFacts(0, 0, number=1, rests=[], rest_bars=[], written=9),
             SystemFacts(0, 1, number=6, rests=[4, 4], rest_bars=[6, 12], written=14),
             SystemFacts(1, 0, number=17, rests=[3], rest_bars=[2], written=10)]
    lines = tr.take_bars_from_detections(
        facts, {0: [(5, []), (5, [2, 4])], 1: [(6, [0, 3])]})
    assert [(f.written, f.rest_bars) for f in facts] == [(5, []), (5, [2, 4]), (10, [2])]
    assert len(lines) == 1 and lines[0].startswith("page 1:")


def test_a_cover_is_no_page_that_failed():
    """A real part's first two pages, a cover and a list of instruments, stood
    among the doubts to answer.  A page between two pages of music stays."""
    from sheeets import transcribe as t

    doubts = [t.Doubt(t.PAGE_FAILED, "the engine could not read this page", page=page) for page in (1, 3, 5, 6)]
    spans = [t.PageRead(page=page, first_measure=0, measures=8, parts=1) for page in (2, 4)]
    t.covers(doubts, {"pages": [{"page": page, "systems": 0} for page in (1, 3, 5)]}, spans)
    assert [bool(d.resolved) for d in doubts] == [True, False, True, False]


@pytest.mark.parametrize("jobs", [1, 3])
def test_a_card_that_is_gone_stops_the_reading_and_is_not_a_page_that_failed(two_pages, tmp_path, jobs):
    """Everything here catches Exception page by page, so that one bad page
    costs a page; a lost graphics card would then cost every page, or the
    reading its speed, with one line among the warnings (2026-12-31)."""
    from sheeets.recognize.card import CardGone

    class Cardless(Canned):
        def recognize_page(self, image, out_dir):
            raise CardGone("CUDA finds no card (error 100)")

    with pytest.raises(CardGone):
        tr.transcribe(two_pages, tmp_path / "out.musicxml", engine=Cardless({}), jobs=jobs,
                      workdir=tmp_path / "work", preview=False, readings=["plain"])


def test_what_an_engine_remarks_on_a_page_is_among_the_reading_s_warnings(two_pages, tmp_path):
    class Remarking(Canned):
        def remarks(self, image, out_dir):
            return ["read on the processor"] if Path(image).stem.startswith("page002") else []

    engine = Remarking({"page001": page([BAR]), "page002": page([BAR], time=None)})
    result = tr.transcribe(two_pages, tmp_path / "out.musicxml", engine=engine,
                           workdir=tmp_path / "work", preview=False, readings=["plain"])
    assert [line for line in result.warnings if "processor" in line] == [
        "page 2 (plain reading): read on the processor"]


def test_a_page_with_staves_drawn_in_is_drawn_anew_and_an_older_pictures_reading_goes(tmp_path, monkeypatch):
    """A kept work folder held a page with seven of its nine one-line staves
    drawn in; the better finder's picture was never made, since the file was
    there, and the page came back 12 bars short (2027-01-01)."""
    pages, xml = tmp_path / "pages", tmp_path / "xml"
    pages.mkdir(), xml.mkdir()
    image = pages / "page001.png"
    Image.fromarray(np.full((40, 40), 255, dtype=np.uint8)).save(image)

    def drawing(value):
        monkeypatch.setitem(tr.render._REGISTRY, "oneline",
                            lambda page: np.full_like(page, value))

    def read():
        (xml / "page001-oneline.musicxml").write_text("old")
        (pages / "page001-oneline.dets_v7_40.json").write_text("old")

    drawing(10)
    path = tr._rendered(image, "oneline", pages, kept=xml)
    read()
    tr._rendered(image, "oneline", pages, kept=xml)
    assert len(list(xml.iterdir())) == 1                    # the same picture: its reading is kept
    drawing(20)
    assert tr._rendered(image, "oneline", pages, kept=xml) == path
    assert np.asarray(Image.open(path)).max() == 20
    assert not list(xml.iterdir()) and sorted(p.name for p in pages.iterdir()) == [
        "page001-oneline.png", "page001.png"]


def test_a_page_enlarged_past_what_can_be_opened_again_is_brought_under_the_limit(tmp_path, monkeypatch):
    # a page of small print came to 242 million pixels; the picture library
    # refuses to open that, and the whole second engine was lost to one page
    import numpy as np
    from PIL import Image

    image = tmp_path / "page001.png"
    Image.fromarray(np.full((100, 80), 255, np.uint8)).save(image)
    monkeypatch.setattr(tr.render, "get",
                        lambda _name: lambda page: np.repeat(np.repeat(page, 10, 0), 10, 1))
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 200_000)    # twice this is refused
    path = tr._rendered(image, "levels-fit30", tmp_path, most_pixels=100_000)
    with Image.open(path) as im:
        assert im.width * im.height <= 100_000 and im.height > im.width
    kept = path.stat().st_mtime_ns
    assert tr._rendered(image, "levels-fit30", tmp_path, most_pixels=100_000) == path
    assert path.stat().st_mtime_ns == kept
