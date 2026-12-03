"""A bar read into voices and slots and written back (`sheeets.streams`)."""

import copy
from fractions import Fraction as F
from xml.etree import ElementTree as ET

import pytest

from sheeets import edits, notes, streams
from sheeets.edits import Refused

from tests.test_edits import bar, note, score


def frame(tree, index=0):
    return edits.frames(tree.getroot().find("part"))[index]


def again(tree):
    for part in tree.getroot().findall("part"):
        for measure, now in zip(part.findall("measure"), edits.frames(part)):
            streams.write(part, streams.read(measure, now))


def heard(tree):
    return [[sorted(e.key() for e in b.events) for b in staff.bars] for staff in notes.staves(tree)]


WORDS = '<direction placement="above"><direction-type><words>Solo</words></direction-type></direction>'


def test_a_bar_written_back_is_the_bar_it_was():
    back = "<backup><duration>16</duration></backup>"
    tree = score(
        note("C4") + WORDS + note("D4", "half", 8) + note("E4", chord=True, ticks=8, kind="half") + note("F4")
        + back + "<forward><duration>4</duration></forward>" + note("A3", "quarter", 4, voice="2")
        + "<barline location='right'><bar-style>light-heavy</bar-style></barline>",
        note("bar", ticks=16))
    was = copy.deepcopy(tree)
    again(tree)
    assert heard(tree) == heard(was)
    plain = [[c.tag for c in bar(t) if c.tag not in ("backup", "forward")] for t in (tree, was)]
    assert plain[0] == plain[1]
    assert [c.tag for c in bar(tree, 1)] == ["note"]


def test_a_text_keeps_its_time_when_the_notes_under_it_are_others():
    tree = score(note("C4") + note("D4") + WORDS + note("E4") + note("F4"))
    part = tree.getroot().find("part")
    made = streams.read(bar(tree), frame(tree))
    key = ("1", 1)
    made.voices[key], gone = streams.take(made.voices[key], F(1), F(4), key, frame(tree))
    made.voices[key] += streams.rests(F(1), F(4), key, frame(tree))
    streams.write(part, made)
    assert len(gone) == 3
    # (the rests on beats two and three are one half, which begins before it)
    assert [c.tag for c in bar(tree)].count("direction") == 1
    assert streams.read(bar(tree), frame(tree)).hung[0].at == 2


@pytest.mark.parametrize("length, at, rest, want", [
    (F(1), F(0), False, ["quarter"]), (F(3), F(0), False, ["half."]), (F(5, 2), F(0), False, ["half", "eighth"]),
    (F(1), F(1, 2), False, ["quarter"]), (F(1), F(1, 2), True, ["eighth", "eighth"]),
    (F(2), F(1), True, ["quarter", "quarter"]), (F(3), F(1), True, ["quarter", "half"]),
    (F(4), F(0), True, ["whole"]), (F(3, 4), F(1, 4), True, ["16th", "eighth"])])
def test_a_length_is_written_so_that_the_beats_are_seen(length, at, rest, want):
    tree = score(note("bar", ticks=16))
    got = streams.spell(length, at, frame(tree), rest)
    assert [k + "." * d for k, d in got] == want
    assert sum(edits.TYPES[k] * (2 - F(1, 2 ** d)) for k, d in got) == length


def test_a_length_made_of_thirds_is_refused_outside_a_tuplet():
    with pytest.raises(Refused):
        streams.spell(F(1, 3), F(0), frame(score(note("bar", ticks=16))))


TRIPLET = "<time-modification><actual-notes>3</actual-notes><normal-notes>2</normal-notes></time-modification>"


def test_a_plain_note_takes_a_whole_triplet_and_not_half_of_one():
    third = [note(p, "eighth", 4).replace("<type>eighth</type>", f"<type>eighth</type>{TRIPLET}")
             for p in ("C4", "D4", "E4")]
    tree = score("".join(third) * 2 + note("F4", "half", 24), divisions=12)
    made = streams.read(bar(tree), frame(tree))
    slots, key = made.voices[("1", 1)], ("1", 1)
    assert streams.tuplets(slots) == [(0, 3), (3, 6)]
    kept, gone = streams.take(slots, F(0), F(1), key, frame(tree))
    assert len(gone) == 3 and kept[0].at == 1
    with pytest.raises(Refused):
        streams.take(slots, F(0), F(1, 2), key, frame(tree))
    kept, gone = streams.take(slots, F(1, 3), F(2, 3), key, frame(tree), (3, 2))
    assert len(gone) == 1 and len(kept) == 6
