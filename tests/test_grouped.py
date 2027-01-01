"""One doubt for one cause, however many bars it is in (`grouped`)."""

from xml.etree import ElementTree as ET

from sheeets import dropped_bars, grouped, noteheads, several_parts, two_engines
from sheeets.transcribe import Doubt


def _tree(bars=20, first=1, held=lambda k: ""):
    return ET.ElementTree(ET.fromstring(
        "<score-partwise><part-list><score-part id='P1'/></part-list><part id='P1'>"
        + "".join(f"<measure number='{k + first}'>{held(k)}</measure>" for k in range(bars)) + "</part></score-partwise>"))


def _heads(measure, *seen):
    detail, offers = noteheads.unsure_said(seen)
    return Doubt("notehead-differs", detail, page=1, part="P1", measure=measure, number=str(measure + 1),
                 suggestions=offers, seen=list(seen))


def test_the_printed_numbers_are_said_as_runs():
    assert grouped.bars_said(["3", "7", "12", "13", "14", "15"]) == "Bars: 3, 7, 12-15."
    assert grouped.bars_said(["8", "9", "X1"]) == "Bars: 8, 9, X1."


def test_one_odd_head_all_through_a_part_is_one_doubt():
    """149 of 153 bars of one part had a doubt for the head on its snare line."""
    doubts = [_heads(k, ("other", "C5", 0), ("other", "C5", 1.5)) for k in (1, 2, 3, 5, 8)]
    (one,) = grouped.together(_tree(), doubts)
    assert one.bars == [1, 2, 3, 5, 8] and one.measure == 1 and one.number == "2" and one.staff == 1
    assert one.detail.endswith("  Bars: 2-4, 6, 9.") and one.shape is None and one.suggestions == []
    assert one.heads[0] == [1, "C5", 0.0] and len(one.heads) == 10
    assert "seen" not in one.as_dict() and one.as_dict()["bars"] == [1, 2, 3, 5, 8]


def test_each_line_and_shape_is_its_own_doubt_and_a_lone_head_stays_at_its_bar():
    doubts = [_heads(k, ("x", "C5", 0), *([("triangle", "E5", 1)] if k == 3 else [])) for k in range(6)]
    found = grouped.together(_tree(), doubts)
    assert [(d.bars, d.shape) for d in found] == [(None, None), ([0, 1, 2, 3, 4, 5], "x")]
    assert found[0].measure == 3 and "E5@1" in found[0].detail and "C5" not in found[0].detail
    assert "bars" not in found[0].as_dict()


def test_few_bars_and_settled_ones_are_left_as_they_are():
    few = [_heads(k, ("x", "C5", 0)) for k in range(3)]
    assert len(grouped.together(_tree(), few)) == 3
    settled = [_heads(k, ("x", "C5", 0)) for k in range(5)]
    settled[2].resolved = "written"
    found = grouped.together(_tree(), settled)
    assert [d.bars for d in found] == [None, [0, 1, 3, 4]]


def test_bars_that_all_add_up_to_the_same_wrong_sum_are_one_doubt_and_empty_ones_another():
    def short(total):
        return [Doubt("bar-length", f"adds up to {total} of a whole note where the metre asks for 3/4", part="P1", measure=k,
                      number=str(k + 1)) for k in range(5)]
    (one,) = grouped.together(_tree(), short("5/4"))
    assert one.bars == [0, 1, 2, 3, 4] and "add up to 5/4" in one.detail and "time signature" in one.detail
    (one,) = grouped.together(_tree(), short("0"))      # 23 such on one part's second staff (2027-01-01)
    assert one.bars == [0, 1, 2, 3, 4] and "nothing was read" in one.detail and "time signature" not in one.detail


def test_a_second_reading_under_another_clef_is_one_doubt():
    """A bass drum part under a percussion clef, read the second time as under
    a bass clef, had a doubt on 49 of its 55 bars."""
    def note(kind, step, octave):
        name = ("step", "octave") if kind == "pitch" else ("display-step", "display-octave")
        return (f"<note><{kind}><{name[0]}>{step}</{name[0]}><{name[1]}>{octave}</{name[1]}></{kind}>"
                "<duration>4</duration><type>whole</type></note>")

    start = "<attributes><divisions>1</divisions></attributes>"
    mine = _tree(6, held=lambda k: start * (k == 0) + note("unpitched", "FA"[k % 2], 4))
    again = _tree(6, held=lambda k: start * (k == 0) + (note("pitch", "AC"[k % 2], 2 + k % 2) if k != 4 else note("pitch", "G", 3)))
    doubts = two_engines.reread_doubts(mine, again, [("P1", 1, k) for k in range(6)], [], asked=False)
    found = grouped.together(mine, doubts)
    assert [d.bars for d in found] == [None, [0, 1, 2, 3, 5]]
    assert "another clef" in found[1].detail and found[1].detail.endswith("Bars: 1-3, 4, 6.".replace("1-3, 4", "1-4"))


def test_a_part_put_behind_another_takes_the_bars_of_its_doubts_along():
    (one,) = grouped.together(_tree(), [_heads(k, ("x", "C5", 0)) for k in range(4)])
    moved = several_parts._moved(one, {"P1": "P2"}, 10, 0)
    assert moved.measure == 10 and moved.bars == [10, 11, 12, 13] and moved.heads[0][0] == 10
    later = several_parts._moved(one, {"P1": "P2"}, 0, 59)
    assert later.number == "60" and later.detail.endswith("Bars: 60-63.")


def _sign(kind):
    return f"<attributes><measure-style><measure-repeat type='{kind}'>1</measure-repeat></measure-style></attributes>"


def test_a_question_reaches_the_bars_that_repeat_its_bar_and_is_asked_once():
    """3 of 14 bars under a sign that nothing was asked about were wrong, each
    a copy of a wrong bar (a musician's lot of 96, 2027-01-01)."""
    tree = _tree(held=lambda k: _sign("start") if k == 4 else _sign("stop") if k == 7 else "")
    asked = Doubt("second-reading-differs", "the two differ.", part="P1", measure=3, number="4")
    again = Doubt("second-reading-differs", "the two differ.", part="P1", measure=5, number="6")
    other = Doubt("printed-signature", "a time signature", part="P1", measure=3, number="4")
    one, two, three = grouped.with_repeats(tree, [asked, again, other])
    assert one.repeats == [4, 5, 6] and one.detail.endswith("when this is: bars 5-7.")
    assert not one.resolved and two.resolved == grouped.ASKED
    assert three.repeats is None and "repeats" not in three.as_dict()


def test_a_question_only_a_repeated_bar_has_stays():
    tree = _tree(held=lambda k: _sign("start") if k == 4 else _sign("stop") if k == 7 else "")
    lone = Doubt("second-reading-differs", "the two differ.", part="P1", measure=5, number="6")
    assert grouped.with_repeats(tree, [lone]) == [lone]


def test_the_same_line_at_the_head_of_every_part_is_asked_once():
    """An arranger's name was asked about 22 times in one book of parts."""
    name = "composer read as 'A. Name/Arr B. Other' and not written: it does not read as a name"
    doubts = [Doubt("front-matter", name, page=k, part=f"P{k}") for k in (1, 2, 3)]
    doubts += [Doubt("front-matter", "another line", page=2, part="P2"),
               Doubt("front-matter", name, page=4, part="P4", resolved="written")]
    found = grouped.headings(doubts)
    assert [(d.part, bool(d.resolved)) for d in found] == [("P1", False), ("P2", False), ("P4", True)]
    assert found[0].detail.endswith("The same stands at the head of 2 more parts.")
    assert found[1].detail == "another line"
