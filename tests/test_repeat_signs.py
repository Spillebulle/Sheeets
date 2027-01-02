"""Bar-repeat signs: what Copisteria saw, what it wrote, and what is said.

No engine here: the MusicXML and the `.reading.json` are built in each test,
shaped the way Copisteria writes them -- a bar it read nothing in is a measure
holding only a `<forward>`, and a bar it wrote out from a sign is the bar
before again, as notes.
"""

from xml.etree import ElementTree as ET

from sheeets import dropped_bars, repeat_signs
from sheeets.transcribe import Doubt, PageRead

EMPTY = "<forward><duration>4</duration></forward>"


def _n(step="C", value="quarter", rest=False):
    return ("<note>" + ("<rest/>" if rest else
                        f"<unpitched><display-step>{step}</display-step>"
                        "<display-octave>5</display-octave></unpitched>")
            + f"<duration>1</duration><voice>1</voice><type>{value}</type></note>")


A = _n("C") * 4
B = _n("E") * 4
REST = _n(rest=True) * 4


def _score(*measures, pitched=False):
    inner = []
    for i, m in enumerate(measures):
        head = ("<attributes><divisions>1</divisions><time><beats>4</beats>"
                "<beat-type>4</beat-type></time><clef><sign>percussion</sign></clef>"
                "</attributes>") if i == 0 else ""
        inner.append(f'<measure number="{i + 1}">{head}{m}</measure>')
    return ET.ElementTree(ET.fromstring(
        '<score-partwise version="4.0"><part-list><score-part id="P1">'
        '<part-name>P1</part-name></score-part></part-list>'
        f'<part id="P1">{"".join(inner)}</part></score-partwise>'))


def _sign(cls="mRpt", det=0.6, real=0.95):
    return {"real": {"det": det, "p": real}, "cls": {"v": cls, "p": 1.0, "det": cls}}


def _note():
    return {"real": {"det": 1.0, "p": 1.0},
            "cls": {"v": "note_quarter", "p": 1.0, "det": "note_quarter"}}


def _reading(*bars):
    """One line of bars, each a list of tokens after its measure token."""
    tokens, i = {}, 0
    for b, bar in enumerate(bars):
        tokens[str(i)] = {"cls": {"v": "measure", "p": 1.0},
                          "clef": {"v": "percussion" if b == 0 else None}}
        i += 1
        for token in bar:
            tokens[str(i)] = token
            i += 1
    return {"tokens": tokens, "staves": 1, "systems": 1}


def _page(count):
    return [PageRead(page=1, first_measure=0, measures=count, parts=1)]


def _seen(tree, *bars):
    count = len(tree.getroot().find("part").findall("measure"))
    return repeat_signs.seen(tree, _page(count), {1: _reading(*bars)})


def test_a_repeat_sign_is_placed_in_the_bar_copisteria_s_reading_puts_it_in():
    """Its reading lists every box under the measure it fell in, so the sign
    is placed without measuring anything on the page.  Both the detector's
    confidence and the reading's own verdict are kept: on nine engraved cases
    (2026-11-12) the detector's confidence in a sign that was really there
    ran from 0.50 up, and what decided whether notes were written was the
    reading's verdict, not that number."""
    tree = _score(A, A, EMPTY)
    signs = _seen(tree, [_note()] * 4, [_sign(det=0.58, real=0.9)], [_sign(det=0.51, real=0.16)])
    assert signs == {(0, 1): repeat_signs.Sign("mRpt", 0.58, True),
                     (0, 2): repeat_signs.Sign("mRpt", 0.51, False)}


def test_a_reading_that_does_not_hold_the_page_s_bars_places_no_sign():
    tree = _score(A, A, A)
    assert _seen(tree, [_note()] * 4, [_sign()]) == {}


def test_a_bar_written_out_from_a_sign_is_the_bar_before_again():
    tree = _score(A, A, B, B)
    signs = _seen(tree, [_note()] * 4, [_sign()], [_note()] * 4, [_sign()])
    assert repeat_signs.written_out(tree, _page(4), signs) == [(0, 1), (0, 3)]


def test_a_sign_in_a_bar_that_holds_other_notes_is_not_a_bar_written_out():
    """The reading kept a sign and the bar's notes are not the bar before's:
    notes were read in the bar as well, and the sign may be a mistake."""
    tree = _score(A, B)
    signs = _seen(tree, [_note()] * 4, [_note()] * 4 + [_sign()])
    assert repeat_signs.written_out(tree, _page(2), signs) == []


def test_a_sign_after_an_empty_bar_repeats_the_last_bar_that_held_anything():
    """Copisteria copies the last bar it wrote anything in, not the bar next
    door.  On the photographed part (2026-11-12) three signs follow one bar;
    it saw the first and third, wrote the middle bar empty, and the third is
    the first bar again."""
    tree = _score(A, A, EMPTY, A)
    signs = _seen(tree, [_note()] * 4, [_sign()], [], [_sign()])
    assert repeat_signs.written_out(tree, _page(4), signs) == [(0, 1), (0, 3)]


def test_a_two_bar_sign_is_not_a_bar_written_out():
    """`multiRpt` is treated by Copisteria as the one-bar sign: it writes the
    one bar before again, which is not what a two-bar sign means.  Such a
    bar is never marked or forgiven."""
    tree = _score(A, B, B)
    signs = _seen(tree, [_note()] * 4, [_note()] * 4, [_sign("multiRpt")])
    assert repeat_signs.written_out(tree, _page(3), signs) == []


def test_a_sign_bar_whose_bar_before_was_replaced_is_a_doubt_and_is_not_rewritten():
    """A sign says "the bar before again".  When the bar before is taken from
    the other engine after Copisteria copied it, the copy is the old bar.
    Writing it out afresh never happened on the eighteen engraved runs, so it
    is not done unmeasured: the bar is listed, with the bar to repeat."""
    tree = _score(A, A, B)
    was = repeat_signs.shapes(tree, [(0, 1)])
    measures = tree.getroot().find("part").findall("measure")
    for old in measures[0].findall("note"):
        measures[0].remove(old)
    measures[0].extend(ET.fromstring(f"<m>{_n('G') * 4}</m>"))
    still, stale = repeat_signs.follow(tree, _page(3), [(0, 1)], was)
    assert still == []
    assert [(d["kind"], d["measure"]) for d in stale] == [(repeat_signs.UNREAD, 1)]
    assert stale[0]["suggestions"] == ["repeat bar 1 as it now stands"]
    assert [n.findtext("unpitched/display-step") for n in measures[1].findall("note")] == ["C"] * 4


def test_a_sign_bar_that_was_itself_replaced_is_left_alone_and_not_marked():
    tree = _score(A, A, B)
    was = repeat_signs.shapes(tree, [(0, 1)])
    measures = tree.getroot().find("part").findall("measure")
    for old in measures[1].findall("note"):
        measures[1].remove(old)
    measures[1].extend(ET.fromstring(f"<m>{_n('G') * 4}</m>"))
    assert repeat_signs.follow(tree, _page(3), [(0, 1)], was) == ([], [])
    assert [n.findtext("unpitched/display-step") for n in measures[1].findall("note")] == ["G"] * 4


def test_bars_written_out_from_signs_are_marked_as_repeats_and_keep_their_notes():
    """The file says what the page prints.  A run is opened on its first bar
    and closed on the bar after its last: Verovio, which draws the review
    screen, drew every bar to the end of the piece as a sign after a start
    with no stop (78 signs for the 10 printed, measured 2026-11-12)."""
    tree = _score(A, A, A, B, B)
    before = [len(m.findall("note")) for m in tree.getroot().iter("measure")]
    assert repeat_signs.mark(tree, [(0, 1), (0, 2), (0, 4)]) == 3
    measures = tree.getroot().find("part").findall("measure")
    kinds = [[(r.get("type"), r.text) for r in m.iterfind(
        "attributes/measure-style/measure-repeat")] for m in measures]
    assert kinds == [[], [("start", "1")], [], [("stop", None)], [("start", "1")]]
    assert [len(m.findall("note")) for m in measures] == before


def test_marking_twice_marks_once():
    tree = _score(A, A, B)
    repeat_signs.mark(tree, [(0, 1)])
    repeat_signs.mark(tree, [(0, 1)])
    assert len(list(tree.getroot().iter("measure-repeat"))) == 2   # one start, one stop


def _differ(measure, detail="read twice and the two differ"):
    return Doubt("engines-differ", detail, part="P1", measure=measure, number=str(measure + 1),
                 suggestions=["the reading at audiveris: (empty)"])


def test_a_bar_written_out_from_a_sign_is_not_listed_when_the_other_engine_left_it_empty():
    """Audiveris writes a bar-repeat sign as an empty bar, so its bar is not a
    second reading of the notes.  On the nine engraved cases (2026-11-12) the
    bars Copisteria wrote out from a sign it kept were the key's bar whenever
    the bar they repeat was; listing each one sent a person to a right bar."""
    tree, other = _score(A, A, B), _score(A, EMPTY, B)
    assert repeat_signs.forgive([_differ(1)], tree, other, [(0, 1)]) == ([], 1)


def test_the_bars_written_out_from_signs_are_named_once_per_page():
    tree = _score(A, A, A, B, B)
    (said,) = repeat_signs.written_doubts(tree, _page(5), [(0, 1), (0, 2), (0, 4)])
    assert said["kind"] == repeat_signs.WRITTEN and said["measure"] == 1 and said["page"] == 1
    assert "3 bars" in said["detail"] and "2, 3, 5" in said["detail"]
    assert said["resolved"] and said["part"] == "P1"


def test_a_sign_bar_the_other_engine_read_notes_in_stays_listed_and_says_so():
    """Two readings of one bar are still two readings: on the photographed
    part Audiveris read a note in one of the bars Copisteria saw a sign in."""
    tree, other = _score(A, A, B), _score(A, B, B)
    doubts, dropped = repeat_signs.forgive([_differ(1)], tree, other, [(0, 1)])
    assert dropped == 0
    assert doubts[0].kind == "engines-differ"
    assert "bar-repeat sign" in doubts[0].detail


def test_a_sign_bar_is_not_forgiven_against_a_reading_with_other_staves():
    """Rows are paired by their place in the file.  Where the second engine
    wrote one staff as two parts, each resting where the other plays, its
    first part's empty bar is not its reading of the bar: the other part may
    hold the notes (2026-11-13, when such files began to be compared bar by
    bar; before that no bar of them had a doubt to forgive)."""
    tree, other = _score(A, A, B), _score(A, EMPTY, B)
    more = _score(REST, B, REST).getroot().find("part")
    more.set("id", "P2")
    other.getroot().append(more)
    doubts, dropped = repeat_signs.forgive([_differ(1)], tree, other, [(0, 1)])
    assert dropped == 0 and [d.measure for d in doubts] == [1]


def test_a_doubt_on_another_bar_is_left_alone():
    tree, other = _score(A, A, B), _score(A, EMPTY, EMPTY)
    doubts, dropped = repeat_signs.forgive([_differ(2)], tree, other, [(0, 1)])
    assert dropped == 0 and doubts[0].measure == 2 and doubts[0].detail == _differ(2).detail


def test_with_no_sign_seen_the_doubts_come_back_as_they_were():
    tree, other = _score(A, A), _score(A, EMPTY)
    given = [_differ(1)]
    assert repeat_signs.forgive(given, tree, other, []) == (given, 0)


def test_a_sign_the_reading_set_aside_in_an_empty_bar_is_a_doubt_with_the_bar_to_repeat():
    """The detector saw the sign and the reading judged it not there, so the
    bar came out with nothing in it; Audiveris writes the same, the engines
    agree, and nothing said so."""
    tree = _score(A, EMPTY, B)
    signs = _seen(tree, [_note()] * 4, [_sign(det=0.51, real=0.16)], [_note()] * 4)
    (doubt,) = repeat_signs.unread_doubts(tree, _page(3), signs)
    assert doubt["kind"] == repeat_signs.UNREAD and doubt["measure"] == 1
    assert doubt["part"] == "P1" and doubt["number"] == "2"
    assert "set it aside" in doubt["detail"]
    assert doubt["suggestions"][0].startswith("repeat the previous bar (bar 1)")


def test_an_empty_bar_after_music_on_a_page_with_signs_is_a_doubt():
    """The detector misses signs outright: on the photographed part five of
    thirteen have no box at any confidence, each an empty bar beside a sign
    it did see.  A bar is never printed with nothing in it."""
    tree = _score(A, A, EMPTY, EMPTY, B)
    signs = _seen(tree, [_note()] * 4, [_sign()], [], [], [_note()] * 4)
    found = repeat_signs.unread_doubts(tree, _page(5), signs)
    assert [d["measure"] for d in found] == [2, 3]
    assert "may be a sign" in found[0]["detail"]
    assert all("bar 2" in d["suggestions"][0] for d in found)


def test_an_empty_bar_on_a_page_with_no_sign_seen_is_not_a_doubt():
    """Without a sign anywhere on the page an empty bar is a rest the detector
    missed: 28 such bars on the engraved percussion pieces, clean, none of
    them wrong against its key, on pages where no sign was reported (0
    repeat-sign boxes on 314 pages that print none)."""
    tree = _score(A, EMPTY, B)
    assert repeat_signs.unread_doubts(tree, _page(3), {}) == []


def test_an_empty_bar_on_a_page_whose_reading_does_not_line_up_is_a_doubt_when_signs_were_kept():
    """Where one clef head the reading missed merges two of its lines, no
    sign of the page is placed in a bar, and its empty bars were said
    nothing of: on the 56 real finding scans 4 such pages held 36 empty bars
    after music, 35 of them a one-bar sign on the page (one most likely a
    bar of a two-bar sign).  The page's kept sign is the witness; which bar
    it stands in is not known, and the doubt says so."""
    tree = _score(A, A, EMPTY, B, EMPTY, REST, EMPTY)
    reading = _reading([_note()] * 4, [_sign()], [], [_note()] * 4)   # four bars of seven
    readings = {1: reading}
    assert repeat_signs.seen(tree, _page(7), readings) == {}
    signed = repeat_signs.signed_pages(tree, _page(7), readings)
    assert signed == {1}
    found = repeat_signs.unread_doubts(tree, _page(7), {}, signed)
    assert [d["measure"] for d in found] == [2, 4]
    assert "does not line up" in found[0]["detail"]
    assert repeat_signs.unread_doubts(tree, _page(7), {}) == []


def test_a_page_whose_reading_kept_no_sign_or_lines_up_is_not_signed():
    tree = _score(A, A, EMPTY)
    assert repeat_signs.signed_pages(tree, _page(3), {1: _reading([_note()] * 4, [])}) == set()
    assert repeat_signs.signed_pages(
        tree, _page(3), {1: _reading([_note()] * 4, [_sign(real=0.1)])}) == set()
    lined = _reading([_note()] * 4, [_sign()], [])
    assert repeat_signs.signed_pages(tree, _page(3), {1: lined}) == set()


def test_an_empty_bar_after_a_bar_of_rest_is_not_a_doubt():
    tree = _score(A, A, REST, EMPTY)
    signs = _seen(tree, [_note()] * 4, [_sign()], [], [])
    assert repeat_signs.unread_doubts(tree, _page(4), signs) == []


def test_the_check_for_unread_signs_changes_nothing_in_the_file():
    tree = _score(A, A, EMPTY)
    before = ET.tostring(tree.getroot())
    repeat_signs.unread_doubts(tree, _page(3), _seen(tree, [_note()] * 4, [_sign()], []))
    assert ET.tostring(tree.getroot()) == before


# ------------------------------------------------ through the two engines

from sheeets import two_engines as two, witness  # noqa: E402
from tests.test_notes import note  # noqa: E402
from tests.test_transcribe import BAR, Canned, page  # noqa: E402
from tests.test_two_engines import _CannedWithReading, other_bar, run, scan  # noqa: E402,F401

NOTHING = "<forward><duration>16</duration></forward>"


def test_through_two_engines_a_bar_written_out_from_a_sign_is_marked_and_not_listed(
        scan, tmp_path):  # noqa: F811
    """The photographed part, 2026-11-12: six of its listed bars were bars
    Copisteria saw a sign in and wrote out, against Audiveris's empty bar."""
    reading = _reading([_note()] * 4, [_sign()], [_note()] * 4)
    first = _CannedWithReading({"page001": page([BAR, BAR, other_bar()])}, reading)
    second = Canned({"page001": page([BAR, note(bar_rest=True), other_bar()])})
    result = run(scan, tmp_path, first, second)
    assert [d for d in result.doubts if d.kind == two.ENGINES_DIFFER] == []
    (said,) = [d for d in result.doubts if d.kind == repeat_signs.WRITTEN]
    assert said.measure == 1 and said.number == "2"
    measures = ET.parse(result.musicxml).getroot().find("part").findall("measure")
    assert measures[1].find("attributes/measure-style/measure-repeat").get("type") == "start"
    assert measures[2].find("attributes/measure-style/measure-repeat").get("type") == "stop"
    assert len(measures[1].findall("note")) == 4


def test_through_two_engines_an_empty_bar_holding_a_sign_set_aside_is_listed(
        scan, tmp_path):  # noqa: F811
    reading = _reading([_note()] * 4, [_sign(det=0.51, real=0.16)], [_note()] * 4)
    first = _CannedWithReading({"page001": page([BAR, NOTHING, other_bar()])}, reading)
    second = Canned({"page001": page([BAR, note(bar_rest=True), other_bar()])})
    result = run(scan, tmp_path, first, second)
    (doubt,) = [d for d in result.doubts if d.kind == repeat_signs.UNREAD]
    assert doubt.measure == 1 and doubt.suggestions[0].startswith("repeat the previous bar")
    measures = ET.parse(result.musicxml).getroot().find("part").findall("measure")
    assert measures[1].find("note") is None


def test_a_bar_written_out_from_a_sign_is_not_held_against_the_notes_copisteria_read():
    """`witness` compares the note values the reading kept in a bar with the
    notes the file writes there.  In a bar written out from a sign the
    reading holds the sign and no note, so every such bar was listed
    ("written and not read 2 eighth"): all eight on the photographed part."""
    tree = _score(_n(value="quarter") * 4, _n(value="quarter") * 4)
    readings = {1: _reading([_note()] * 4, [_sign()])}
    assert witness.reading_doubts(tree, _page(2), readings) == []


# ------------------------------------------------------- the two-bar sign


def test_a_two_bar_sign_copisteria_wrote_as_one_bar_is_a_doubt_naming_the_two_bars():
    """The two-bar sign stands across a barline.  On the engraved cases
    (2026-11-12) Copisteria's detector saw it (`multiRpt`), its front end
    made one bar of the two the sign covers, and its writer filled that bar
    with the one bar before: a bar short for every sign and the wrong half
    of the music, in a bar that adds up."""
    tree = _score(A, B, B, A)
    signs = _seen(tree, [_note()] * 4, [_note()] * 4, [_sign("multiRpt", det=0.88)], [_note()] * 4)
    (doubt,) = repeat_signs.two_bar_doubts(tree, _page(4), signs)
    assert doubt["kind"] == repeat_signs.TWO_BAR and doubt["measure"] == 2
    assert "two bars" in doubt["detail"] and "multiRpt 0.88" in doubt["detail"]
    assert doubt["suggestions"] == ["replace this bar with bars 1 and 2 again"]


def test_a_second_two_bar_sign_repeats_the_same_two_bars_as_the_first():
    tree = _score(A, B, B, B)
    signs = _seen(tree, [_note()] * 4, [_note()] * 4, [_sign("multiRpt")], [_sign("multiRpt")])
    found = repeat_signs.two_bar_doubts(tree, _page(4), signs)
    assert [d["suggestions"] for d in found] == [["replace this bar with bars 1 and 2 again"]] * 2


def test_a_two_bar_sign_the_reading_set_aside_is_not_a_doubt_of_this_kind():
    tree = _score(A, B, A)
    signs = _seen(tree, [_note()] * 4, [_note()] * 4, [_note()] * 4 + [_sign("multiRpt", real=0.1)])
    assert repeat_signs.two_bar_doubts(tree, _page(3), signs) == []


# ----------------------------------------- the second engine as a witness

SIGNED = ('<attributes><measure-style><measure-repeat type="start">1</measure-repeat>'
          "</measure-style></attributes>")
CLOSED = ('<attributes><measure-style><measure-repeat type="stop"/></measure-style>'
          "</attributes>")


def test_an_empty_bar_the_second_engine_read_a_sign_in_says_so():
    """On a clean engraving Audiveris reads the sign itself: it marks the bar
    `<measure-repeat>` and writes the bar before out (all 10 of the first
    engraved case, 2026-11-12; none on any of eight real scans).  Where
    Copisteria left the bar empty that is a second witness for the fix."""
    tree = _score(A, EMPTY, B)
    other = _score(A, SIGNED + A, CLOSED + B)
    doubts = [Doubt(repeat_signs.UNREAD, "nothing was read in this bar", part="P1", measure=1),
              Doubt("engines-differ", "read twice and the two differ", part="P1", measure=1),
              Doubt("engines-differ", "read twice and the two differ", part="P1", measure=2)]
    assert repeat_signs.second_saw(doubts, tree, other) == 2
    assert all("audiveris read a bar-repeat sign" in d.detail for d in doubts[:2])
    assert "bar-repeat" not in doubts[2].detail


# ------------------------------------------------- a sign among the notes


def test_a_sign_kept_in_a_bar_that_holds_its_own_notes_is_a_doubt_about_a_beat_repeat():
    """Slashes that repeat a beat have no class in Copisteria's detector and
    neither engine writes the beats they stand for: the bar comes out with
    the printed notes only, the engines agree on it, and on the first
    engraved case (2026-11-12) six of ten such bars had no doubt at all.
    Its detector reports the slashes as a bar-repeat sign often enough to
    say so (seven of those ten bars)."""
    tree = _score(A, B, A)
    signs = _seen(tree, [_note()] * 4, [_note()] * 2 + [_sign(det=0.63)], [_note()] * 4)
    (doubt,) = repeat_signs.inside_doubts(tree, _page(3), signs)
    assert doubt["kind"] == repeat_signs.INSIDE and doubt["measure"] == 1
    assert "beat" in doubt["detail"] and "mRpt 0.63" in doubt["detail"]


def test_a_bar_written_out_from_a_sign_is_not_a_doubt_about_a_beat_repeat():
    tree = _score(A, A)
    signs = _seen(tree, [_note()] * 4, [_sign()])
    assert repeat_signs.inside_doubts(tree, _page(2), signs) == []


def test_a_sign_set_aside_in_a_bar_of_notes_is_not_a_doubt():
    tree = _score(A, B)
    signs = _seen(tree, [_note()] * 4, [_note()] * 4 + [_sign(real=0.2)])
    assert repeat_signs.inside_doubts(tree, _page(2), signs) == []


# ------------------------------------ an empty bar two witnesses call a sign


def test_an_empty_bar_the_second_engine_read_a_sign_in_is_written_out_and_listed():
    """Copisteria read nothing in the bar and Audiveris read a one-bar repeat
    sign there.  The bar is set to what the page prints: Copisteria's own bar
    before, again -- not Audiveris's notes, whose pitches are the worse of
    the two.  The doubt stays, resolved."""
    tree = _score(A, EMPTY, B)
    other = _score(A, SIGNED + A, CLOSED + B)
    doubts = [Doubt(repeat_signs.UNREAD, "nothing was read in this bar", part="P1", measure=1,
                    suggestions=["repeat the previous bar (bar 1)"])]
    bars = repeat_signs.fill(tree, _page(3), {}, other, doubts)
    assert bars == [(0, 1)]
    measures = tree.getroot().find("part").findall("measure")
    assert [n.findtext("unpitched/display-step") for n in measures[1].findall("note")] == ["C"] * 4
    assert measures[1].find("forward") is None
    (doubt,) = doubts
    assert doubt.resolved and "audiveris read a bar-repeat sign" in doubt.detail


def test_an_empty_bar_gets_a_doubt_when_it_is_filled_on_a_page_copisteria_saw_no_sign_on():
    tree = _score(A, EMPTY, B)
    other = _score(A, SIGNED + A, CLOSED + B)
    doubts = []
    assert repeat_signs.fill(tree, _page(3), {}, other, doubts) == [(0, 1)]
    assert [(d.kind, d.measure, bool(d.resolved)) for d in doubts] == [(repeat_signs.UNREAD, 1, True)]


def test_a_filled_bar_the_engines_now_agree_on_is_no_longer_listed_as_differing():
    tree = _score(A, EMPTY, B)
    other = _score(A, SIGNED + A, CLOSED + B)
    doubts = [_differ(1), _differ(2)]
    repeat_signs.fill(tree, _page(3), {}, other, doubts)
    assert [(d.kind, d.measure) for d in doubts] == [("engines-differ", 2), (repeat_signs.UNREAD, 1)]


def test_an_empty_bar_under_the_second_engine_s_two_bar_sign_is_not_filled():
    """The bar before is the wrong bar for a two-bar sign."""
    tree = _score(A, B, EMPTY, EMPTY)
    two_bar = SIGNED.replace('type="start"', 'type="start" slashes="2"').replace(">1<", ">2<")
    other = _score(A, B, two_bar + A, B)
    doubts = []
    assert repeat_signs.fill(tree, _page(4), {}, other, doubts) == []
    assert doubts == []


def test_an_empty_bar_with_no_witness_to_a_sign_is_not_filled():
    tree = _score(A, EMPTY, B)
    other = _score(A, EMPTY, B)
    signs = _seen(tree, [_note()] * 4, [], [_note()] * 4)
    assert repeat_signs.fill(tree, _page(3), signs, other, []) == []
    assert tree.getroot().find("part").findall("measure")[1].find("note") is None


def test_through_two_engines_an_empty_bar_the_second_engine_calls_a_sign_is_filled_and_marked(
        scan, tmp_path):  # noqa: F811
    first = Canned({"page001": page([BAR, NOTHING, other_bar()])})
    second = Canned({"page001": page([BAR, SIGNED + BAR, CLOSED + other_bar()])})
    result = run(scan, tmp_path, first, second)
    measures = ET.parse(result.musicxml).getroot().find("part").findall("measure")
    assert len(measures[1].findall("note")) == 4
    assert measures[1].find("attributes/measure-style/measure-repeat").get("type") == "start"
    assert [d for d in result.doubts if d.kind == two.ENGINES_DIFFER] == []
    (doubt,) = [d for d in result.doubts if d.kind == repeat_signs.UNREAD]
    assert doubt.resolved and doubt.measure == 1


def test_an_empty_bar_under_the_second_engine_s_two_bar_sign_says_which_sign():
    """Empty bars left open on the engraved cases (2026-11-12): 19, and 18 of
    them under a two-bar sign Audiveris read, where "repeat the previous bar"
    is the wrong candidate."""
    tree = _score(A, B, EMPTY, EMPTY)
    two_bar = SIGNED.replace('type="start"', 'type="start" slashes="2"')
    other = _score(A, B, two_bar + A, B)
    doubts = [Doubt(repeat_signs.UNREAD, "nothing was read in this bar", part="P1", measure=2)]
    assert repeat_signs.second_saw(doubts, tree, other) == 1
    assert "two-bar repeat sign" in doubts[0].detail


# ------------------------------------------- bar numbers named in the words


def test_the_bars_a_doubt_names_are_said_by_their_numbers_after_the_rests():
    """The doubts here are made before the multi-bar rests are given their
    counts, which number every later bar afresh: one scan's stale-copy doubt
    said "repeat bar 87" of what is bar 118 in the reading, and an open
    "repeat the previous bar (bar N)" was then refused by the take route,
    which checks N against the bar before as it now stands."""
    stale = Doubt(repeat_signs.UNREAD, "this bar ... holds bar 87 as copisteria first read it",
                  suggestions=["repeat bar 87 as it now stands"])
    unread = Doubt(repeat_signs.UNREAD, "nothing was read",
                   suggestions=["repeat the previous bar (bar 87): C5@0+1",
                                "or a whole-bar rest, if that is what the original prints"])
    written = Doubt(repeat_signs.WRITTEN, "3 bars of page 2 are printed as a bar-repeat sign, "
                    "as an engine read it: bars 87, 88 and 90 and 2 more. Each holds")
    other = Doubt("split-bar", "bars 87 to 90 look like one printed bar", suggestions=["merge bars 87 to 90"])
    page = Doubt("missing-bars", "number 6 of them (bar 87 as the original counts), after bar 88")
    dropped_bars.retell([stale, unread, written, other, page],
                        {"87": "118", "88": "119", "90": "121", "2": "9"})
    assert stale.suggestions == ["repeat bar 118 as it now stands"]
    assert "holds bar 118 as" in stale.detail
    assert unread.suggestions[0].startswith("repeat the previous bar (bar 118):")
    assert "bars 118, 119 and 121 and 2 more" in written.detail
    assert "page 2" in written.detail
    assert other.detail.startswith("bars 118 to 121 look") and other.suggestions == ["merge bars 118 to 121"]
    assert page.detail == "number 6 of them (bar 87 as the original counts), after bar 119"


def test_the_rest_counts_renumber_the_bars_a_repeat_doubt_names(monkeypatch, tmp_path):
    """`two_engines.rests_as_printed`: a rest given its count of three puts
    two bars in before the doubt's bar, and the bar it offers to repeat is
    named by its new number, as the doubt's own bar is."""
    from sheeets import rest_counts, two_engines
    from sheeets.transcribe import TranscribeResult

    tree = ET.ElementTree(ET.fromstring(
        '<score-partwise><part id="P1">' + "".join(
            f'<measure number="{n}"/>' for n in (1, 2, 3, 4)) + "</part></score-partwise>"))

    def as_printed(tree, *args, **kwargs):
        part = tree.getroot().find("part")
        for _k in range(2):
            part.insert(1, ET.Element("measure"))
        for n, measure in enumerate(part.findall("measure"), 1):
            measure.set("number", str(n))
        return [], [(0, 2)]

    monkeypatch.setattr(rest_counts, "as_printed", as_printed)
    doubt = Doubt(repeat_signs.UNREAD, "nothing was read", page=1, part="P1", measure=3,
                  number="4", suggestions=["repeat the previous bar (bar 3): C5@0+1"])
    main = TranscribeResult(source="piece", engine="copisteria", musicxml=tmp_path / "x",
                            report=tmp_path / "y", preview=None, parts=[], measures=4,
                            pages=[PageRead(page=1, first_measure=0, measures=4, parts=1)],
                            doubts=[], warnings=[])
    warnings: list[str] = []
    two_engines.rests_as_printed(tree, tmp_path, main, [doubt], warnings, lambda _: None)
    assert not warnings
    assert (doubt.measure, doubt.number) == (5, "6")
    assert doubt.suggestions == ["repeat the previous bar (bar 5): C5@0+1"]


def test_a_bar_under_a_sign_is_written_out_again_when_its_bar_has_changed_since():
    """2027-01-01: a head written in from the drawing, after the signs of two
    bars had been written out, was missing from every bar that repeats it."""
    tree = _score(_n("C"), _n("D"), _n("C"), _n("D"), _n("E"))
    repeat_signs.mark_longer(tree, [(0, 2, 2)])
    measures = tree.getroot().find("part").findall("measure")
    measures[0].extend(ET.fromstring(f"<m>{_n('G')}</m>"))
    assert repeat_signs.renewed(tree) == 1
    assert repeat_signs._shape(measures[2].findall("note")) == repeat_signs._shape(measures[0].findall("note"))
    assert len(measures[3].findall("note")) == len(measures[4].findall("note")) == 1
    assert repeat_signs.renewed(tree) == 0


def test_a_long_rest_put_in_under_signs_ends_them():
    """The stroke was written into each bar of a printed rest of three."""
    note = "<note><rest/><duration>4</duration></note>"
    stroke = ("<note><unpitched><display-step>C</display-step><display-octave>5</display-octave></unpitched>"
              "<duration>4</duration><type>whole</type></note>")

    def style(what):
        return f"<attributes><measure-style>{what}</measure-style></attributes>"

    tree = ET.ElementTree(ET.fromstring(
        "<score-partwise><part id='P1'>" + "".join(f"<measure number='{k}'>{body}</measure>" for k, body in enumerate((
            stroke, style("<measure-repeat type='start'>1</measure-repeat>") + stroke,
            style("<multiple-rest>3</multiple-rest>") + note, note, note,
            style("<measure-repeat type='stop'/>") + stroke), 1)) + "</part></score-partwise>"))
    assert repeat_signs.ended_by_rests(tree) == 1 and repeat_signs.renewed(tree) == 0
    bars = tree.getroot().findall("part/measure")
    assert [b.find("note/rest") is not None for b in bars] == [False, False, True, True, True, False]
    assert [(b.get("number"), e.get("type")) for b in bars for e in b.iter("measure-repeat")] == [("2", "start"), ("3", "stop")]
    assert repeat_signs.ended_by_rests(tree) == 0


def test_a_bar_under_a_sign_follows_the_heads_of_its_bar():
    """23 copies on 56 scans had round heads where the bar they repeat has its
    crosses: the heads are judged by their ink, and under a sign there is none
    (2027-01-02)."""
    tree = _score(_n("C"), _n("C"), _n("C"))
    measures = tree.getroot().find("part").findall("measure")
    repeat_signs.mark_longer(tree, [(0, 1, 1), (0, 2, 1)])
    ET.SubElement(measures[0].find("note"), "notehead").text = "x"
    repeat_signs.renewed(tree)
    assert [m.find("note").findtext("notehead") for m in measures] == ["x", "x", "x"]
    assert repeat_signs.renewed(tree) == 0
