"""The numbers at the lines held against the finished reading (`line_numbers`)."""

from dataclasses import replace
from xml.etree import ElementTree as ET

from sheeets import line_numbers, review, ruled
from sheeets.transcribe import BAR_COUNT, Doubt, PageRead


def part(*lines, pickup=False):
    """A file of one part: how many bars each line of page 1 holds."""
    body, number = "", 0 if pickup else 1
    for row, bars in enumerate(lines):
        for k in range(bars):
            head = '<print new-system="yes"/>' if row and not k else ""
            body += f'<measure number="{number}">{head}</measure>'
            number += 1
    return ET.ElementTree(ET.fromstring(f'<score-partwise><part id="P1">{body}</part></score-partwise>')), \
        [PageRead(page=1, first_measure=0, measures=sum(lines), parts=1)]


def numbers(*values):
    return {(1, row): value for row, value in enumerate(values) if value}


def old(system, resolved=""):
    return Doubt(BAR_COUNT, f"page 1 system {system}: 2 bar(s) the original has and the recognition does not; "
                 "nothing was put in, so every bar after this system is numbered 2 too low", page=1, resolved=resolved)


def test_a_line_short_of_the_next_number_is_said_and_no_record_there_is_settled():
    tree, spans = part(4, 3, 4)
    doubts = [old(2, "the reading now holds every bar the original draws here")]
    found = line_numbers.held(tree, spans, numbers(1, 5, 10), {1: 3}, doubts)
    assert [(d["measure"], d["number"], d["resolved"]) for d in found] == [(4, "5", "")]
    assert "2 bars missing" in found[0]["detail"]
    assert doubts[0].resolved == line_numbers.SAID
    assert found[0]["kind"] in review.MISSING


def test_a_shortfall_made_good_since_is_answered():
    """Two doubts said 14 and 21 bars too few where the rests had been put back (2027-01-01)."""
    tree, spans = part(4, 5, 4)
    doubts = [old(2)]
    assert line_numbers.held(tree, spans, numbers(1, 5, 10), {1: 3}, doubts) == []
    assert doubts[0].resolved == line_numbers.AGREES


def test_bars_too_many_are_said():
    tree, spans = part(6, 4, 4)
    found = line_numbers.held(tree, spans, numbers(1, 5, 9), {1: 3}, [])
    assert len(found) == 1 and "2 bars too many" in found[0]["detail"] and "too high" in found[0]["detail"]


def test_a_number_both_neighbours_deny_is_a_number_misread():
    tree, spans = part(4, 4, 4, 4)
    assert line_numbers.held(tree, spans, numbers(1, 5, 3, 13), {1: 4}, []) == []


def test_a_movement_that_begins_again_costs_only_the_step_across_it():
    tree, spans = part(4, 4, 4, 3, 4)
    found = line_numbers.held(tree, spans, numbers(1, 5, 1, 5, 9), {1: 5}, [])
    assert [d["measure"] for d in found] == [12]


def test_the_end_of_a_part_is_held_against_its_last_number():
    tree, spans = part(4, 4, 4)
    found = line_numbers.held(tree, spans, numbers(1, 5, 9), {1: 3}, [], end=14)
    assert len(found) == 1 and "to the end" in found[0]["detail"] and "2 bars missing" in found[0]["detail"]


def test_a_page_seen_to_have_other_lines_than_the_file_says_nothing():
    tree, spans = part(4, 3, 4)
    assert line_numbers.held(tree, spans, numbers(1, 5, 10), {1: 4}, []) == []


def test_a_pickup_is_not_counted():
    tree, spans = part(5, 4, pickup=True)
    assert line_numbers.held(tree, spans, numbers(1, 5), {1: 2}, []) == []


def test_a_mark_in_a_frame_that_is_the_bars_own_number_is_the_lines_number():
    """11 and 34 read as 1 and 31 at the heads of their lines: a part with every bar was said to lack 18."""
    tree, spans = part(10, 12, 11, 11)
    measures = tree.getroot().find("part").findall("measure")
    for at in (10, 33):
        measures[at].append(ET.fromstring(f"<direction><direction-type><rehearsal>{at + 1}</rehearsal>"
                                          "</direction-type></direction>"))
    read = numbers(0, 1, 23, 31)
    assert line_numbers.held(tree, spans, read, {1: 4}, []) == []
    measures[10].find(".//rehearsal").text = "3"            # a mark with a count of its own says nothing
    assert line_numbers.held(tree, spans, read, {1: 4}, [])


def test_a_bar_said_to_be_lacking_on_one_line_is_answered_by_that_lines_numbers():
    """Put in since by its sign's ink, and still said to be unknown."""
    tree, spans = part(4, 5, 4)
    said = [Doubt("missing-bars", f"the original draws 5 bars in line {row} of page 1, and the reading has none for "
                  "number 4 of them", page=1, measure=6) for row in (2, 3)]
    line_numbers.held(tree, spans, numbers(1, 5, 10), {1: 3}, said)
    assert [d.resolved for d in said] == [line_numbers.AGREES, ""]


def test_a_rest_without_a_sign_is_answered_where_its_line_holds_a_rest_and_every_bar():
    def lacking():
        return Doubt("rest-count-unread", "line 2 of this page shows a multi-bar rest (a thick line across the "
                     "staff) that the first engine has no sign for", page=1)
    tree, spans = part(4, 5, 4)
    doubts = [lacking()]
    line_numbers.held(tree, spans, numbers(1, 5, 10), {1: 3}, doubts)
    assert not doubts[0].resolved           # the bars are there, and no rest among them
    style = ET.SubElement(ET.SubElement(tree.getroot().find("part").findall("measure")[5], "attributes"),
                          "measure-style")
    ET.SubElement(style, "multiple-rest").text = "3"
    line_numbers.held(tree, spans, numbers(1, 5, 11), {1: 3}, doubts)
    assert not doubts[0].resolved           # a bar short
    line_numbers.held(tree, spans, numbers(1, 5, 10), {1: 3}, doubts)
    assert doubts[0].resolved == line_numbers.AGREES


def test_a_last_bar_left_open_gives_no_number_of_the_last_bar():
    """2027-01-01: one publisher closes the last bar of a movement with no
    barline.  The drawing's last bar was then the one before it, and three
    parts were said to hold a bar too many."""
    bars = [ruled.Bar(100, 200), ruled.Bar(200, 300)]
    closed = ruled.Line(1, 50, 5, 100, 302, bars, 7, 7, True)
    assert line_numbers.from_drawing([closed])[2] == 8
    assert line_numbers.from_drawing([replace(closed, x1=400)])[2] is None


def test_an_unread_rest_on_a_short_line_is_offered_the_count_the_numbers_leave_room_for():
    """Rests of 4, 4 and one not read before a line numbered 12: it is a rest of 3."""
    def unread(at):
        return Doubt(line_numbers.UNREAD, "the number could not be read; the reading has one bar of rest",
                     page=1, measure=at)
    tree, spans = part(9, 4, 4)
    doubts = [unread(8)]
    assert len(line_numbers.held(tree, spans, numbers(1, 12, 16), {1: 3}, doubts)) == 1
    assert doubts[0].suggestions == ["a rest of 3 bars"] and not doubts[0].resolved
    doubts = [unread(3), unread(8)]
    line_numbers.held(tree, spans, numbers(1, 12, 16), {1: 3}, doubts)
    assert not doubts[0].suggestions and not doubts[1].suggestions


def test_a_number_that_leaves_no_room_for_the_bars_on_its_line_is_misread():
    """13 was read as 1 and 24 as 2 (2027-01-02); the lines hold twelve, eleven and nine bars."""
    tree, spans = part(12, 11, 9, 5)
    assert line_numbers.held(tree, spans, numbers(1, 1, 2, 33), {1: 4}, []) == []


def test_a_rest_of_many_bars_is_one_bar_of_its_line():
    tree, spans = part(9, 4, 4)
    ET.SubElement(ET.SubElement(ET.SubElement(tree.find(".//measure"), "attributes"), "measure-style"),
                  "multiple-rest").text = "8"
    found = line_numbers.held(tree, spans, numbers(1, 3, 7), {1: 3}, [])
    assert len(found) == 1 and "7 bars too many" in found[0]["detail"]


def mark(tree, number, text):
    ET.SubElement(ET.SubElement(ET.SubElement(tree.find(f".//measure[@number='{number}']"), "direction"),
                                "direction-type"), "rehearsal").text = text


def test_marks_that_are_their_bars_own_numbers_deny_a_number_misread():
    """A part that prints no numbers but 9, 18 and 30 in frames, each on its bar, was said to lack eight bars."""
    tree, spans = part(17, 7, 9, 6)
    for number in (9, 18, 30):
        mark(tree, number, str(number))
    assert line_numbers.held(tree, spans, numbers(1, None, 16, None), {1: 4}, []) == []


def test_marks_that_agree_either_side_of_a_line_answer_what_was_said_of_it():
    tree, spans = part(4, 5, 4)
    mark(tree, 3, "3")
    mark(tree, 11, "11")
    doubts = [old(2), old(1)]
    assert line_numbers.held(tree, spans, {(1, 2): 10}, {1: 3}, doubts) == []
    assert [bool(d.resolved) for d in doubts] == [True, False]     # nothing vouches for the bars before 3


def test_a_number_that_makes_one_line_too_long_and_the_next_too_short_is_misread():
    """24 was read as 10 after a line whose rest of 9 was read as 2: one question, of the seven bars."""
    tree, spans = part(16, 3, 3, 3)
    found = line_numbers.held(tree, spans, numbers(1, 14, 27, 30), {1: 4}, [])
    assert len(found) == 1 and "7 bars missing" in found[0]["detail"]


def test_a_bar_too_many_on_the_last_numbered_line_is_still_said():
    tree, spans = part(5, 6, 4)
    found = line_numbers.held(tree, spans, numbers(1, 6, 11), {1: 3}, [])
    assert len(found) == 1 and "1 bar too many" in found[0]["detail"]
