"""A bar the first engine dropped, put in from the second.

No engine here.  The first engine's file and the second's are built in each
test, one part of one staff with system breaks written the way each engine's
run leaves them, and the page's barlines are given as `missing_bars._edges`
returns them: per line (bars counted level with the clef, bars the first
engine drops from the line's start, from its end).
"""

from xml.etree import ElementTree as ET

from sheeets import decisions, dropped_bars, notes
from sheeets.transcribe import Doubt, PageRead
from tests.test_notes import note

A = note("C") + note("D") + note("E") + note("F")
B = note("G") + note("A") + note("B") + note("C", 5)
C = note("E") + note("E") + note("G") + note("G")
D = note("F") + note("A") + note("F") + note("A")
E = note("D") + note("D") + note("D") + note("D")
REST = note(bar_rest=True, duration=16)


def score(*lines, clef=("G", 2), time=(4, 4), key=0, start=1):
    """One part; each line a list of bars, a system break before every line
    but the first."""
    body, number = [], start
    for row, line in enumerate(lines):
        for at, bar in enumerate(line):
            head = ""
            if row and not at:
                head = '<print new-system="yes"/>'
            if number == start:
                head += (f"<attributes><divisions>4</divisions><key><fifths>{key}</fifths></key>"
                         f"<time><beats>{time[0]}</beats><beat-type>{time[1]}</beat-type></time>"
                         f"<clef><sign>{clef[0]}</sign><line>{clef[1]}</line></clef></attributes>")
            body.append(f'<measure number="{number}">{head}{bar}</measure>')
            number += 1
    return ET.ElementTree(ET.fromstring(
        '<score-partwise version="4.0"><part-list><score-part id="P1"><part-name>P1</part-name>'
        f'</score-part></part-list><part id="P1">{"".join(body)}</part></score-partwise>'))


def spans(tree):
    return [PageRead(page=1, first_measure=0,
                     measures=len(tree.getroot().find("part").findall("measure")), parts=1)]


def every(tree):
    return {("P1", index) for index in range(len(tree.getroot().find("part").findall("measure")))}


def lines(*counts):
    """The page's lines as the barlines count them, nothing predicted dropped."""
    return {1: [(count, 0, 0) for count in counts]}


def put_in(tree, other, shown, settled=None, doubts=None):
    doubts = [] if doubts is None else doubts
    found, pages = dropped_bars.put_in(
        tree, other, every(other) if settled is None else settled,
        spans(tree), spans(other), shown, doubts)
    return found, pages, doubts


def bars(tree):
    return [[e.pitch for e in bar.notes] for bar in notes.staves(tree)[0].bars]


def test_a_bar_the_page_shows_and_the_second_engine_read_is_put_in():
    """Nine engraved cases of bar-repeat signs and 43 engraved percussion
    pieces, clean and photocopied (2026-11-13): 47 runs of bars passed these
    guards, 56 bars, and against the keys every one was exactly the bar the
    file lacked -- 370 notes on the repeat-sign cases, ten bars of rest on the
    percussion.  Copisteria drops a bar at the end of a line that holds
    nothing its detector counts as music; Audiveris had it."""
    tree, other = score([A, B, D], [C, A]), score([A, B, C, D], [C, A])
    found, pages, doubts = put_in(tree, other, lines(4, 2))
    assert found == [2]
    assert bars(tree) == bars(other)
    assert [m.get("number") for m in tree.getroot().iter("measure")] == list("123456")
    assert pages[0].measures == 6
    said = [d for d in doubts if d.kind == dropped_bars.KIND]
    assert len(said) == 1 and said[0].measure == 2 and said[0].number == "3"
    assert said[0].resolved and "audiveris" in said[0].detail
    assert any("take this bar out" in fix for fix in said[0].suggestions)


def test_the_bars_after_it_keep_their_doubts():
    """A doubt names its bar by index and by printed number; both move."""
    tree, other = score([A, B, D], [C, A]), score([A, B, C, D], [C, A])
    doubts = [Doubt("bar-length", "before", part="P1", measure=1, number="2"),
              Doubt("bar-length", "after", part="P1", measure=3, number="4"),
              Doubt("missing-bars", "the page", page=1)]
    put_in(tree, other, lines(4, 2), doubts=doubts)
    assert [(d.measure, d.number) for d in doubts[:3]] == [(1, "2"), (4, "5"), (None, None)]


def test_a_bar_put_in_at_the_start_of_a_line_takes_the_line_s_break():
    tree, other = score([A, B], [D, A]), score([A, B], [C, D, A])
    found, _pages, _doubts = put_in(tree, other, {1: [(2, 0, 0), (3, 1, 0)]})
    assert found == [2]
    measures = tree.getroot().find("part").findall("measure")
    assert [m.find("print") is not None for m in measures] == [False, False, True, False, False]
    assert bars(tree) == bars(other)


def test_nothing_is_put_in_where_the_page_shows_no_more_bars_than_the_file_holds():
    """A timpani piece (clean): Audiveris had two more bars in a line where
    Copisteria's barlines count the two the file holds; they were a rest the
    engines count differently, and putting them in made two bars the key does
    not have.  Every other guard passed."""
    tree, other = score([A, B, D], [C, A]), score([A, B, C, D], [C, A])
    found, _pages, doubts = put_in(tree, other, lines(3, 2))
    assert found == [] and not doubts
    assert len(bars(tree)) == 5


def test_nothing_is_put_in_where_the_second_engine_counts_another_number_of_bars_in_the_line():
    tree, other = score([A, B, D], [C, A]), score([A, B, C, D], [C, A])
    assert put_in(tree, other, lines(5, 2))[0] == []


def test_nothing_is_put_in_that_the_second_engine_read_differently_each_time():
    """Unsettled bars with notes: four runs on the percussion pieces, all four
    worse (one of them 40 notes worse: a bar of 36 notes that was two bars)."""
    tree, other = score([A, B, D], [C, A]), score([A, B, C, D], [C, A])
    assert put_in(tree, other, lines(4, 2), settled=every(other) - {("P1", 2)})[0] == []


def test_nothing_is_put_in_that_does_not_add_up():
    short = note("E") + note("E") + note("G")
    tree, other = score([A, B, D], [C, A]), score([A, B, short, D], [C, A])
    assert put_in(tree, other, lines(4, 2))[0] == []


def test_nothing_is_put_in_from_under_another_clef():
    tree = score([A, B, D], [C, A])
    other = score([A, B, C, D], [C, A], clef=("F", 4))
    assert put_in(tree, other, lines(4, 2))[0] == []


def test_a_neighbour_the_engines_read_differently_leaves_the_place_uncertain():
    """Which of two bars is the missing one is decided by the notes the
    engines share either side of it."""
    tree, other = score([A, E, D], [C, A]), score([A, B, C, D], [C, A])
    assert put_in(tree, other, lines(4, 2))[0] == []


def test_the_first_engine_s_own_dropped_edge_places_a_bar_of_rest():
    """The ten bars put in on the percussion pieces: a whole-bar rest at the
    end of a line, which Copisteria's detections say it dropped
    (`missing_bars.edge_drops`), with a bar after it the engines read alike or
    none at all."""
    nearly = note("G") + note("A") + note("B") + note("D", 5)   # one note read differently
    tree, other = score([A, nearly], [C, A]), score([A, B, REST], [C, A])
    found, _pages, doubts = put_in(tree, other, {1: [(3, 0, 1), (2, 0, 0)]})
    assert found == [2]
    assert bars(tree)[2] == []
    assert "rest" in doubts[0].detail


def test_only_the_notes_come_across():
    """Audiveris's words are what it reads worst (`two_engines._dress`)."""
    wordy = ('<attributes><clef><sign>F</sign><line>4</line></clef></attributes>'
             '<direction><direction-type><words>Title</words></direction-type></direction>'
             + C.replace("</note>", "<lyric><text>la</text></lyric></note>", 1))
    tree, other = score([A, B, D], [C, A]), score([A, B, C, D], [C, A])
    other.getroot().find("part").findall("measure")[2][:] = list(
        ET.fromstring(f"<measure>{wordy}</measure>"))
    # the frame is compared as in force, and the clef written in the bar itself is another
    assert put_in(tree, other, lines(4, 2))[0] == []
    other = score([A, B, C, D], [C, A])
    measure = other.getroot().find("part").findall("measure")[2]
    measure.insert(0, ET.fromstring(
        "<direction><direction-type><words>Title</words></direction-type></direction>"))
    measure.find("note").append(ET.fromstring("<lyric><text>la</text></lyric>"))
    assert put_in(tree, other, lines(4, 2))[0] == [2]
    fresh = tree.getroot().find("part").findall("measure")[2]
    assert {child.tag for child in fresh} == {"note"}
    assert fresh.find("note/lyric") is None


def test_a_bar_of_a_multi_bar_rest_is_not_put_in():
    """Its count is the half an engine reads worst, and the page prints one
    bar for it."""
    many = ("<attributes><measure-style><multiple-rest>2</multiple-rest></measure-style>"
            "</attributes>" + REST)
    tree, other = score([A, B], [C, A]), score([A, B, many, REST], [C, A])
    assert put_in(tree, other, {1: [(3, 0, 1), (2, 0, 0)]})[0] == []


def test_a_file_of_two_staves_is_left_alone():
    tree, other = score([A, B, D], [C, A]), score([A, B, C, D], [C, A])
    for one in (tree, other):
        one.getroot().find("part/measure/attributes").append(ET.fromstring("<staves>2</staves>"))
    assert put_in(tree, other, lines(4, 2))[0] == []


def test_a_list_of_bars_kept_by_index_follows_the_bars():
    assert dropped_bars.shifted([(0, 1), (0, 2), (0, 5)], [2, 4]) == [(0, 1), (0, 3), (0, 7)]


def test_a_bar_put_in_can_be_taken_out_again():
    tree, other = score([A, B], [D, A]), score([A, B], [C, D, A])
    was = bars(tree)
    found, _pages, _doubts = put_in(tree, other, {1: [(2, 0, 0), (3, 1, 0)]})
    said = decisions.remove_bar(tree, "P1", found[0])
    assert "3" in said
    assert bars(tree) == was
    measures = tree.getroot().find("part").findall("measure")
    assert [m.get("number") for m in measures] == list("1234")
    assert [m.find("print") is not None for m in measures] == [False, False, True, False]


def test_what_other_doubts_say_of_bars_by_number_follows_the_renumbering():
    """Seen on the first run over the repeat-sign cases: a doubt three bars
    on still said "replace this bar with bars 4 and 5 again" of bars that
    had become 5 and 6."""
    tree, other = score([A, B, D], [C, A]), score([A, B, C, D], [C, A])
    doubts = [Doubt("repeat-sign-unread", "it may repeat bar 3; 2 bars of rest follow bar 1",
                    part="P1", measure=3, number="4",
                    suggestions=["replace this bar with bars 2 and 3 again", "repeat bars 3-4"])]
    put_in(tree, other, lines(4, 2), doubts=doubts)
    assert doubts[0].detail == "it may repeat bar 4; 2 bars of rest follow bar 1"
    assert doubts[0].suggestions == ["replace this bar with bars 2 and 4 again", "repeat bars 4-5"]


def test_a_page_s_missing_bars_are_said_to_be_put_in_once():
    tree, other = score([A, B, D], [C, A]), score([A, B, C, D], [C, A])
    doubts = [Doubt("missing-bars", "copisteria's file holds 5 bars from page 1, and its own "
                    "detections show 6 on the page: about 1 bar of this page may be missing "
                    "from the file; 1 bar after bar 3 (the end of line 1)", page=1, measure=2,
                    number="3", suggestions=["put back the 1 bar the page prints after bar 3"])]
    put_in(tree, other, lines(4, 2), doubts=doubts)
    assert doubts[0].detail.count("put in from audiveris") == 1
    assert doubts[0].resolved and doubts[0].suggestions == []
    assert "now bar 3" in doubts[0].detail


def test_a_two_bar_sign_s_doubt_is_settled_when_its_first_bar_is_put_in():
    """Copisteria writes one bar for a two-bar sign, the second; on the
    repeat-sign cases the bar put in before it was the first of the two."""
    tree, other = score([A, B, D], [C, A]), score([A, B, C, D], [C, A])
    doubts = [Doubt("two-bar-repeat", "the file is a bar short and this bar holds only the "
                    "second", part="P1", measure=2, number="3",
                    suggestions=["replace this bar with bars 1 and 2 again"])]
    put_in(tree, other, lines(4, 2), doubts=doubts)
    assert doubts[0].measure == 3 and doubts[0].resolved and doubts[0].suggestions == []


def test_a_bar_that_is_not_put_in_is_listed_with_the_second_engine_s_bar_as_the_candidate():
    """Where the page's barlines and Audiveris agree a line holds a bar the
    file has not, and one of the other guards fails, the file is left as it
    is and the bar is the doubt's candidate.  On a real percussion part
    (2026-11-13) that is one bar of nine notes, read alike three times, whose
    neighbours the engines read differently."""
    tree, other = score([A, B, D], [C, A]), score([A, B, C, D], [C, A])
    found, _pages, doubts = put_in(tree, other, lines(4, 2), settled=every(other) - {("P1", 2)})
    assert found == [] and len(bars(tree)) == 5
    assert [(d.kind, d.measure, d.number, d.resolved) for d in doubts] == [
        ("missing-bars", 2, "3", "")]
    assert "readings" in doubts[0].detail and "line 1" in doubts[0].detail
    assert doubts[0].suggestions == [
        "put in the bar audiveris read before bar 3: E4@0+1 E4@1+1 G4@2+1 G4@3+1"]


def test_a_candidate_names_its_bar_as_numbered_after_other_bars_were_put_in():
    low = note("E", 3) + note("E", 3) + note("G", 3) + note("G", 3)
    tree = score([A, B, D], [C, A, D])
    other = score([A, B, C, D], [C, A, low, D])
    found, _pages, doubts = put_in(tree, other, lines(4, 4), settled=every(other) - {("P1", 6)})
    assert found == [2]
    listed = [d for d in doubts if d.kind == "missing-bars"]
    assert [(d.measure, d.number) for d in listed] == [(6, "7")]
    assert listed[0].suggestions[0].startswith("put in the bar audiveris read before bar 7: ")
