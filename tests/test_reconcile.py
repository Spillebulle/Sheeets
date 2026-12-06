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