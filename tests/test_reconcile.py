"""What the page's own numbers are allowed to overrule, and what overrules them.

The reconciliation has two witnesses to the same question and they disagree:
the bar numbers printed on the page, and the barlines counted off it.  These
tests are about which one is believed where, because getting that backwards is
not a small error — it silently drops bars out of the middle of a part.
"""

def _facts(number, written, rests=()):
    from sheeets.barnum import SystemFacts

    return SystemFacts(page_index=0, system_index=5, number=number,
                       rests=list(rests), rest_bars=list(range(len(rests))),
                       written=written)


def test_the_barlines_only_put_a_floor_under_the_bar_numbers():
    """System 6 of a timpani part reads its rests as 44, 16, ?, 14, 34 and 3
    — at least a hundred and eleven bars — while the printed numbers say the
    system holds ninety-eight.  The first version of this test added the read
    counts up and threw the span out for disagreeing with them, which is the
    suspect vouching for the witness: those counts are the thing about to be
    corrected against the numbers.  It cost the part seventy-three bars."""
    from sheeets.reconcile import _page_agrees

    assert _page_agrees(98, _facts(59, written=9, rests=[44, 16, None, 14, 34, 3]))


def test_a_number_claiming_fewer_bars_than_the_page_has_barlines_is_refused():
    """"14" read as "4" makes the page before it three bars long, and three
    bars cannot be printed as nine."""
    from sheeets.reconcile import _page_agrees

    assert not _page_agrees(3, _facts(4, written=9, rests=[2]))


def test_more_bars_than_the_paper_holds_needs_a_rest_to_hide_them_in():
    from sheeets.reconcile import _page_agrees

    assert not _page_agrees(24, _facts(4, written=9))       # nowhere to put them
    assert _page_agrees(24, _facts(4, written=9, rests=[None]))


def test_a_system_with_no_barline_count_says_nothing_either_way():
    from sheeets.reconcile import _page_agrees

    assert not _page_agrees(8, _facts(1, written=0))


def _tree(measures: int):
    import xml.etree.ElementTree as ET

    root = ET.Element("score-partwise")
    part = ET.SubElement(root, "part")
    for n in range(measures):
        measure = ET.SubElement(part, "measure")
        measure.set("number", str(n + 1))
        if n == 0:
            ET.SubElement(measure, "print").set("new-system", "yes")
    return ET.ElementTree(root)


def test_a_letter_is_not_placed_in_a_system_whose_bars_did_not_line_up():
    """Its total is right and its insides are not. Measured on a timpani part:
    system 6's ninety-eight bars came out as one seventy-three-bar rest at the
    end instead of the page's 4, 16, 24, 14, 34 and 3, and C, D, E and F
    landed on bars 65, 71, 72 and 76 where the page has 81, 105, 119 and 153.
    A player trusts a letter."""
    from sheeets.retype import _place_marks

    tree = _tree(8)
    placed, note = _place_marks(tree, [(0, 1, "A"), (0, 4, "B")], shaky={0})
    assert placed == 0
    assert "could not be lined up" in note
    assert not list(tree.getroot().iter("rehearsal"))

    placed, note = _place_marks(tree, [(0, 1, "A"), (0, 4, "B")], shaky=set())
    assert placed == 2 and note == ""


def test_letters_that_share_a_bar_or_come_out_of_order_are_all_refused():
    """On the worst photocopy in the fleet the recognition is ten bars short
    of the page, so G and H both clamped to the last bar of their system and
    were engraved on top of each other."""
    from sheeets.retype import _place_marks

    tree = _tree(4)
    placed, note = _place_marks(tree, [(0, 9, "G"), (0, 9, "H")], shaky=set())
    assert placed == 0
    assert "shared a bar or come out of order" in note


class _Fact:
    def __init__(self, written):
        self.written = written


def _spans_tree(per_span):
    """A tree whose systems hold the given numbers of printed bars."""
    import xml.etree.ElementTree as ET

    root = ET.Element("score-partwise")
    part = ET.SubElement(root, "part")
    n = 0
    for bars in per_span:
        for b in range(bars):
            measure = ET.SubElement(part, "measure")
            measure.set("number", str(n + 1))
            n += 1
            if b == 0:
                ET.SubElement(measure, "print").set("new-system", "yes")
    from sheeets import score_xml

    tree = ET.ElementTree(root)
    return tree, score_xml.systems_of(tree)


def test_a_system_the_engine_split_in_two_is_put_back_together():
    """Audiveris splits a printed system often enough to matter, and the
    answer used to be to throw the whole page's bar numbers away — which on
    one part also threw away ten rehearsal letters that had been read
    correctly."""
    from sheeets.reconcile import align_spans

    tree, spans = _spans_tree([4, 3, 5, 6])        # the recognition: four
    facts = [_Fact(4), _Fact(8), _Fact(6)]         # the page: three
    joined = align_spans(facts, spans, tree)
    assert joined == [(0, 4), (4, 12), (12, 18)]


def test_an_alignment_that_is_no_better_than_pairing_off_is_refused():
    from sheeets.reconcile import align_spans

    tree, spans = _spans_tree([4, 4, 4, 4])
    facts = [_Fact(9), _Fact(2), _Fact(7)]         # nothing lines up
    assert align_spans(facts, spans, tree) is None


def test_a_system_the_detector_missed_leaves_a_spare_one_in_the_recognition():
    """The crooked scan in the fleet: thirteen detected systems against the
    recognition's fourteen, and it is the *page* that lost one. Leaving out
    the recognition's first span lines the rest up with a disagreement of four
    bars in ninety, where pairing them off one for one disagrees by thirteen."""
    from sheeets.reconcile import align_spans

    tree, spans = _spans_tree([9, 10, 7, 5, 5, 5, 6, 7, 7, 8, 8, 7, 6, 6])
    facts = [_Fact(n) for n in (10, 7, 6, 5, 5, 7, 7, 7, 9, 8, 7, 6, 7)]
    joined = align_spans(facts, spans, tree)
    assert joined is not None
    assert len(joined) == 13
    assert joined[0] == spans[1]          # the spare first span is left out
    assert joined[-1] == spans[-1]


def _page_with_a_short_rest():
    """One page as Audiveris writes it: two systems, and a multi-measure rest
    the engine read as three bars where the page prints thirteen.

    Measures 0-3 are the first system (a bar of music, then the rest written
    out expanded), 4-5 the second.
    """
    import xml.etree.ElementTree as ET

    root = ET.Element("score-partwise")
    part = ET.SubElement(root, "part")
    part.set("id", "P1")

    def bar(number, *, new_system=False, rest=0, note=False):
        measure = ET.SubElement(part, "measure")
        measure.set("number", str(number))
        if new_system:
            ET.SubElement(measure, "print").set("new-system", "yes")
        attributes = ET.SubElement(measure, "attributes")
        ET.SubElement(attributes, "divisions").text = "4"
        time = ET.SubElement(attributes, "time")
        ET.SubElement(time, "beats").text = "4"
        ET.SubElement(time, "beat-type").text = "4"
        if rest:
            style = ET.SubElement(attributes, "measure-style")
            ET.SubElement(style, "multiple-rest").text = str(rest)
        item = ET.SubElement(measure, "note")
        if note:
            pitch = ET.SubElement(item, "pitch")
            ET.SubElement(pitch, "step").text = "C"
            ET.SubElement(pitch, "octave").text = "4"
        else:
            ET.SubElement(item, "rest").set("measure", "yes")
        ET.SubElement(item, "duration").text = "16"

    bar(1, new_system=True, note=True)
    bar(2, rest=3)
    bar(3)
    bar(4)
    bar(5, new_system=True, note=True)
    bar(6, note=True)
    return ET.ElementTree(root)


def _numbers_for_that_page():
    """What the page prints over it: the rest is thirteen bars, so the second
    system begins at bar 15."""
    from sheeets.barnum import SystemFacts

    return [
        SystemFacts(page_index=0, system_index=0, number=1,
                    rests=[13], rest_bars=[1], written=2),
        SystemFacts(page_index=0, system_index=1, number=15,
                    rests=[], rest_bars=[], written=2),
    ], {(0, 0): 14}


def test_the_spans_handed_back_are_the_ones_the_repair_left_behind():
    """`reconcile` is handed the systems as the engine read them and then
    *inserts measures into them*, so the spans it was given describe a tree
    that no longer exists.  Handing those back is what put every rehearsal
    letter of a timpani part in the wrong bar: page 1's system 6 went in as
    measures 55-80 and came out as 58-156, and page 1 alone grew from 112
    measures to 213.
    """
    from sheeets import score_xml
    from sheeets.reconcile import reconcile

    tree = _page_with_a_short_rest()
    facts, wanted = _numbers_for_that_page()
    assert score_xml.systems_of(tree) == [(0, 4), (4, 6)]

    used: list = []
    reconcile(tree, facts, wanted, page_index=0, shaky=set(), used=used)

    assert score_xml.count_measures(tree) == 16
    assert used == [(0, 14), (14, 16)]
    assert used == score_xml.systems_of(tree)


def test_a_letter_is_placed_by_the_repaired_tree_and_not_by_the_tree_as_read():
    """The same page, end to end.  A letter at the head of the second system
    belongs to measure 14 once the rest has been put back to thirteen bars;
    read through the spans as the engine gave them it lands on measure 4,
    which is the tenth bar of the rest.  On the real part the same arithmetic
    moved G from bar 189 to 81 and H from 205 to 96.
    """
    from sheeets.reconcile import reconcile
    from sheeets.retype import _place_marks

    tree = _page_with_a_short_rest()
    facts, wanted = _numbers_for_that_page()
    used: list = []
    reconcile(tree, facts, wanted, page_index=0, shaky=set(), used=used)

    placed, note = _place_marks(tree, [(1, 0, "A")], shaky=set(), spans=used)
    assert (placed, note) == (1, "")
    measures = tree.getroot().find("part").findall("measure")
    at = [i for i, m in enumerate(measures) if list(m.iter("rehearsal"))]
    assert at == [14]


def test_a_letter_that_would_land_inside_a_multi_bar_rest_is_refused():
    """The guard that would have caught the fault above on its own.

    A rehearsal letter marks the *start* of a passage, and the bars inside a
    multi-measure rest are not bars the page prints — a letter put on one
    splits the rest in two on the paper, which is how the timpani part's
    single 24-bar rest came out as 15 + 9 and its 16 as 13 + 3.  Neither of
    the other two guards can see it: the systems had lined up, so nothing was
    shaky, and the misplaced letters still ascended.
    """
    from sheeets.reconcile import reconcile
    from sheeets.retype import _place_marks

    tree = _page_with_a_short_rest()
    facts, wanted = _numbers_for_that_page()
    reconcile(tree, facts, wanted, page_index=0, shaky=set(), used=[])

    stale = [(0, 4), (4, 6)]                 # the spans as the engine read them
    placed, note = _place_marks(tree, [(1, 0, "A")], shaky=set(), spans=stale)
    assert placed == 0
    assert "inside a multi-bar rest" in note
    assert not list(tree.getroot().iter("rehearsal"))


def test_bars_nobody_read_are_put_in_for_a_part_and_only_reported_for_a_transcription():
    """`retype` pads so that bar 300 is still bar 300 for the player.  The
    file `transcribe` writes is the reading as it is: on a publisher's timpani
    part nine bars of 402 were rests that this had invented, and under that
    goal an invented bar is a suggestion.  The shortfall is still said."""
    from sheeets.reconcile import reconcile

    wanted = {(0, 5): 8}
    padded = _tree(5)
    lines = reconcile(padded, [_facts(1, written=8)], wanted, 0)
    assert len(padded.getroot().find("part").findall("measure")) == 8
    assert any("put in as rests" in line for line in lines)

    as_read = _tree(5)
    lines = reconcile(as_read, [_facts(1, written=8)], wanted, 0, pad=False)
    assert len(as_read.getroot().find("part").findall("measure")) == 5
    assert any("3 bar(s) the original has" in line and "nothing was put in" in line
               for line in lines)


def _system_with_a_rest_run_into_notes(notes_after: int = 2, unit: int = 420):
    """Three bars of a percussion part as the first engine wrote them, and
    the rest of 3 the page prints after them run into the next bar: the
    whole-bar rest, a `<backup>` over the end of the bar, and that bar's
    first notes (an eighth rest and an eighth), as it wrote one on
    2026-12-10."""
    import xml.etree.ElementTree as ET

    root = ET.Element("score-partwise")
    part = ET.SubElement(root, "part")
    for n in range(3):
        measure = ET.SubElement(part, "measure", {"number": str(n + 1)})
        if n == 0:
            ET.SubElement(measure, "print").set("new-system", "yes")
            attributes = ET.SubElement(measure, "attributes")
            ET.SubElement(attributes, "divisions").text = str(unit)
            time = ET.SubElement(attributes, "time")
            ET.SubElement(time, "beats").text = "2"
            ET.SubElement(time, "beat-type").text = "4"
        note = ET.SubElement(measure, "note")
        ET.SubElement(ET.SubElement(note, "pitch"), "step").text = "C"
        ET.SubElement(note, "duration").text = str(2 * unit)
        ET.SubElement(note, "voice").text = "1"
    merged = ET.SubElement(part, "measure", {"number": "4"})
    words = ET.SubElement(merged, "direction")
    ET.SubElement(ET.SubElement(words, "direction-type"), "words").text = "Broad"
    rest = ET.SubElement(merged, "note")
    ET.SubElement(rest, "rest").set("measure", "yes")
    ET.SubElement(rest, "duration").text = str(2 * unit)
    ET.SubElement(rest, "voice").text = "1"
    backup = ET.SubElement(merged, "backup")
    ET.SubElement(backup, "duration").text = str(notes_after * unit // 2)
    dynamic = ET.SubElement(merged, "direction")
    ET.SubElement(ET.SubElement(dynamic, "direction-type"), "dynamics")
    for k in range(notes_after):
        note = ET.SubElement(merged, "note")
        if k == 0:
            ET.SubElement(note, "rest")
        else:
            ET.SubElement(ET.SubElement(note, "pitch"), "step").text = "F"
        ET.SubElement(note, "duration").text = str(unit // 2)
        ET.SubElement(note, "voice").text = "1"
    return ET.ElementTree(root)


def _written(tree):
    part = tree.getroot().find("part")
    return [(m.findtext("attributes/measure-style/multiple-rest") or "",
             ["R" if n.find("rest") is not None else n.findtext("pitch/step")
              for n in m.findall("note")])
            for m in part.findall("measure")]


def _run_fact(rests=(3,)):
    from sheeets.barnum import SystemFacts

    return SystemFacts(page_index=0, system_index=0, number=562, rests=list(rests),
                       rest_bars=[3], written=4)


def test_a_rest_run_into_the_bar_after_it_is_cut_out_and_given_the_count_printed():
    """Seen on five pieces in scan round s8 (2026-12-10), drawn and as
    pictures: the first engine missed the barline after a multi-bar rest and
    wrote the rest and the next bar's first notes as one bar, so the system
    was a bar short and the printed bar numbers wanted one bar more than the
    count read (3, 5, 7, 14 and 3, each the number the page prints).  Round
    s2 refused the count and left the rest one bar, every later bar the whole
    count too low; the old correction made it 4 and wrote the rest over the
    notes.  The bar numbers want 7 here: three bars, a rest of 3, the bar."""
    from sheeets.reconcile import reconcile

    tree = _system_with_a_rest_run_into_notes()
    cut: list = []
    lines = reconcile(tree, [_run_fact()], {(0, 0): 7}, 0, pad=False, cut=cut)
    bars = _written(tree)
    assert [count for count, _ in bars[:7]] == ["", "", "", "3", "", "", ""]
    assert bars[3][1] == ["R"]                     # the rest bar keeps the rest alone
    assert bars[6][1] == ["R", "F"]                # the notes are a bar of their own
    assert len(bars) == 7
    assert any("ran the rest into that bar" in line for line in lines)
    assert not any("nothing was put in" in line for line in lines)
    part = tree.getroot().find("part").findall("measure")
    rest, fresh, count, _where = cut[0]
    assert count == 3 and rest is part[3] and fresh is part[6]
    assert fresh.find("direction/direction-type/dynamics") is not None   # its dynamic went with it
    assert rest.find("direction/direction-type/words").text == "Broad"   # the rest's words stayed
    assert fresh.find("backup") is None


def test_the_bar_cut_off_a_rest_is_one_the_first_engines_reading_has_no_bar_for():
    """The reading of the page holds the rest and those notes as one bar.
    Every later step that lines the page's tokens up with the file's bars
    found one bar more in the file and lined up nothing on the page: on
    bk-057 in round s8 the count over a later rest of 2 went unwritten.  The
    bar carries the mark that steps over it, as a bar the drawing puts in
    does."""
    from sheeets import reconcile as reconcile_mod
    from sheeets import witness

    assert reconcile_mod.NOT_READ == witness.PUT_IN
    tree = _system_with_a_rest_run_into_notes()
    reconcile_mod.reconcile(tree, [_run_fact()], {(0, 0): 7}, 0, pad=False)
    part = tree.getroot().find("part")
    assert witness.printed_bars(part, 0, 7) == [0, 1, 2, 3]
    assert part.findall("measure")[6].get("id").startswith(witness.PUT_IN)


def test_the_drawing_takes_a_bar_reconcile_cut_off_a_rest_as_already_cut():
    """The drawing sees two printed bars over the reading's one (the rest and
    the bar after it) and, finding its notes could not be given to them,
    said "the reading holds them as one ... not cut" on bk-160 in round s8,
    of a bar that had been cut.  It now finds the bar after the rest's own
    measures and takes it for the second printed bar."""
    from sheeets.drawn_bars import _cut_by_reconcile
    from sheeets.reconcile import reconcile

    tree = _system_with_a_rest_run_into_notes()
    reconcile(tree, [_run_fact()], {(0, 0): 7}, 0, pad=False)
    measures = tree.getroot().find("part").findall("measure")
    assert _cut_by_reconcile(measures, 3) is measures[6]
    assert _cut_by_reconcile(measures, 2) is None


def test_a_place_over_the_bar_cut_off_a_rest_is_that_bar_and_not_the_rest():
    """The reading's one bar box holds the rest's sign and the next bar's
    first notes; marks are given their bar by that box, so on bk-102 (round
    s8) the `p` under the whole note after a rest of 5 went onto the rest.
    The box is split between the sign and the first note after it."""
    from sheeets import places
    from sheeets.reconcile import reconcile

    tree = _system_with_a_rest_run_into_notes()
    reconcile(tree, [_run_fact()], {(0, 0): 7}, 0, pad=False)
    part = tree.getroot().find("part")
    sign = {"cls": {"v": "multiRest"}, "real": {"det": 0.9}, "box": [110, 40, 160, 60]}
    head = {"cls": {"v": "note_quarter"}, "real": {"det": 0.9}, "box": [190, 40, 200, 50]}
    rest = places.Bar(0, 3, 100.0, 220.0, 30.0, 70.0, [sign, head])
    before = places.Bar(0, 2, 40.0, 100.0, 30.0, 70.0, [])
    found = places.cut_off(part, [before, rest])
    assert [(b.index, b.x0, b.x1) for b in found] == [(2, 40.0, 100.0), (3, 100.0, 175.0),
                                                      (6, 175.0, 220.0)]
    assert found[2].tokens == [head] and found[1].tokens == [sign]
    assert places.bar_at(found, 195.0).index == 6


def test_only_the_rest_cut_out_is_given_its_count_and_the_others_are_left_to_their_signs():
    """The rests' places come from the first engine's detections, which can
    miss a barline elsewhere in the line than its file did: on bk-057 (round
    s8) they put the rest of 2 one bar late, onto the bar of rest after it,
    and writing it there moved the rest of 2 a bar.  So only the rest that
    was cut out is written; the others are for the count read over their
    own sign, and nothing is placed by bar in the system."""
    import xml.etree.ElementTree as ET

    from sheeets.barnum import SystemFacts
    from sheeets.reconcile import reconcile

    tree = _system_with_a_rest_run_into_notes()
    part = tree.getroot().find("part")
    for _ in range(2):                              # a rest of 2 and a bar of rest
        bar = ET.SubElement(part, "measure", {"number": "9"})
        rest = ET.SubElement(bar, "note")
        ET.SubElement(rest, "rest").set("measure", "yes")
        ET.SubElement(rest, "duration").text = "840"
        ET.SubElement(rest, "voice").text = "1"
    fact = SystemFacts(page_index=0, system_index=0, number=562, rests=[3, 2],
                       rest_bars=[3, 5], written=6)  # the 2 is in bar 5, not 6
    shaky: set[int] = set()
    lines = reconcile(tree, [fact], {(0, 0): 10}, 0, shaky, pad=False)
    bars = _written(tree)
    assert [count for count, _ in bars] == ["", "", "", "3", "", "", "", "", ""]
    assert shaky == {0}
    assert not any("add up to" in line for line in lines)


def test_each_cut_is_said_at_its_bars_and_the_drawing_settles_the_bar_of_notes():
    """The rest is a record (its count is what the page prints); the bar of
    notes after it holds only what the reading had of it (an eighth rest and
    an eighth of a bar of 2/4), so it is open until something confirms it.
    On a drawn page the drawing wrote the whole bar (bk-054 bar 106 in round
    s8: six heads where the reading had two), and then it is answered."""
    from sheeets import confirm, transcribe
    from sheeets.reconcile import reconcile

    tree = _system_with_a_rest_run_into_notes()
    tree.getroot().find("part").set("id", "P1")
    cut: list = []
    reconcile(tree, [_run_fact()], {(0, 0): 7}, 0, pad=False, cut=cut)
    rest, notes = transcribe._cut_doubts(tree, cut, 0)
    assert (rest.kind, rest.measure, rest.part) == (transcribe.AS_PRINTED, 3, "P1") and rest.resolved
    assert "a rest of 3 bars" in rest.detail
    assert (notes.kind, notes.measure, notes.resolved) == (transcribe.BAR_COUNT, 6, "")
    assert "do not fill it" in notes.detail
    confirm.settle([notes], [confirm.Verdict("P1", 1, 6, 1, confirm.AGREES)], {})
    assert notes.resolved


def test_a_rest_run_into_notes_is_not_cut_where_it_does_not_explain_the_shortfall():
    """The cut is the shortfall only where the numbers want exactly one bar
    more per such bar.  Two bars short is something else (bk-101's rests of
    7 and 12 in round s8, with no bar run together), and the count stays
    refused and said."""
    from sheeets.reconcile import reconcile

    tree = _system_with_a_rest_run_into_notes()
    lines = reconcile(tree, [_run_fact()], {(0, 0): 8}, 0, pad=False)
    assert len(tree.getroot().find("part").findall("measure")) == 4
    assert any("add up to 3 where the bar numbers want 5" in line for line in lines)


def test_an_unread_count_is_not_a_reason_to_cut_a_bar():
    """A bar run into the rest is cut only where every count was read: no
    such rest with its count unread was seen, so nothing says what solving
    for it would give."""
    from sheeets import score_xml
    from sheeets.reconcile import _run_together

    tree = _system_with_a_rest_run_into_notes()
    printed = score_xml.written_bars(tree, (0, 4))
    assert _run_together(tree, printed, _run_fact([None]), 7) == []


def test_notes_as_long_as_the_bar_beside_a_whole_bar_rest_are_not_a_rest_run_into_notes():
    """The shape seen was a backup over the end of the bar only: notes as
    long as the bar beside a whole-bar rest are another voice or another
    fault, and are left to the doubts that say so."""
    from sheeets import score_xml

    full = _system_with_a_rest_run_into_notes(notes_after=4)
    short = _system_with_a_rest_run_into_notes(notes_after=2)
    assert score_xml.rest_run_into_notes(full.getroot().find("part").findall("measure")[3]) is None
    assert score_xml.rest_run_into_notes(short.getroot().find("part").findall("measure")[3]) == 2

def test_a_sum_never_overrules_a_number_a_reader_sees_over_the_rest():
    """A printed 3 was made 4 because the bar numbers wanted it, and nobody was
    told (2027-01-02).  Where a reader sees another number the sum is refused; where
    it sees the same one the two bear each other out; where nobody sees any, the
    sum is written and asked about."""
    from sheeets.reconcile import SOLVED, _fit_counts

    counts, note = _fit_counts([4, None], 8, [None, 3])
    assert counts is None and "looks like 3" in note and "4" in note
    counts, note = _fit_counts([4, None], 7, [None, 3])
    assert counts == [4, 3] and SOLVED not in note
    counts, note = _fit_counts([4, None], 7, [None, None])
    assert counts == [4, 3] and SOLVED in note
