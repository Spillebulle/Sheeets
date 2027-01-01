"""The numbers at the lines held against the finished reading (`line_numbers`)."""

from xml.etree import ElementTree as ET

from sheeets import line_numbers, review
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
