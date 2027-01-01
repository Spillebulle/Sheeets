"""Rolls as a drawn page draws them, on pages drawn here in the layer itself.

The pictures `look` returns are painted from the layer's own signs, forty
pixels to a staff space, as `vector.closer` would draw them large.
"""
from __future__ import annotations

from types import SimpleNamespace
from xml.etree import ElementTree as ET

import numpy as np
import pytest

from sheeets import drawn_rolls, places, vector
from sheeets.drawn_rolls import BUZZ

SPACE = 10.0
TOP = 100.0                     # the staff's top line; its bottom line is at 140
ZOOM = 4
STROKE, HEAD, ZED = ("Music", 0xe6), ("Music", 0xcf), ("Music", 0x37)
TWO = ("Music", 0x40)           # two strokes in one character


def _glyph(key, x, y, width=1.5 * SPACE):
    return vector.Glyph(key[0], key[1], x, y, 4 * SPACE, x + width)


def _strokes(x, top, count, key=STROKE, step=0.75):
    """A stack of stroke characters whose middle is `x`."""
    return [_glyph(key, x - 0.75 * SPACE, top + k * step * SPACE) for k in range(count)]


def _staff():
    return [vector.Stroke(50, TOP + k * SPACE, 900, TOP + k * SPACE, 1) for k in range(5)]


def _stem(x, top, bottom):
    return vector.Stroke(x, top, x, bottom, 1)


def _paint(layer, wavy=()):
    """The page at `ZOOM`: lines, slabs, and each character as it looks."""
    page = np.full((400 * ZOOM, 1000 * ZOOM), 255, np.uint8)

    def ink(x0, y0, x1, y1):
        page[int(round(y0 * ZOOM)):max(int(round(y1 * ZOOM)), int(round(y0 * ZOOM)) + 1),
             int(round(x0 * ZOOM)):max(int(round(x1 * ZOOM)), int(round(x0 * ZOOM)) + 1)] = 0

    for s in layer.strokes:
        ink(min(s.x0, s.x1) - s.width / 2 * (s.x0 == s.x1), min(s.y0, s.y1),
            max(s.x0, s.x1) + s.width / 2 * (s.x0 == s.x1), max(s.y0, s.y1) + 1)
    for g in layer.glyphs:
        middle = (g.x + g.right) / 2
        if g.key == STROKE:
            for k in range(-24, 24):          # a bar that rises to the right
                x = middle + k / 4
                ink(x, g.y - 0.6 * SPACE - k / 16, x + 0.3, g.y - 0.2 * SPACE - k / 16)
        elif g.key == TWO:
            for k in range(-24, 24):
                for up in (0.2, 0.9):
                    ink(middle + k / 4, g.y - (up + 0.4) * SPACE - k / 12, middle + k / 4 + 0.3,
                        g.y - up * SPACE - k / 12)
        elif g.key == HEAD:
            ink(g.x, g.y - 5, g.x + 12, g.y + 5)
        elif g.key == ZED:                     # two bars and the slant between them
            ink(g.x, g.y - 12, g.x + 14, g.y - 10)
            ink(g.x, g.y, g.x + 14, g.y + 2)
            for k in range(40):
                ink(g.x + 14 - k * 0.35 - 2, g.y - 10 + k / 4, g.x + 14 - k * 0.35, g.y - 9.5 + k / 4)
    return page


def _look(layer):
    page = _paint(layer)

    def look(_page, x0, y0, x1, y1):
        return page[int(y0 * ZOOM):int(y1 * ZOOM), int(x0 * ZOOM):int(x1 * ZOOM)]
    return look


def _token(cls, x, y, width=14.0, pos=0):
    return {"cls": {"v": cls, "p": 1.0, "det": cls}, "real": {"p": 1.0, "det": 0.99},
            "grace": {"v": "none"}, "pos": {"v": pos}, "box": [x - width / 2, y - 5, x + width / 2, y + 5]}


def _bar(index, tokens):
    return places.Bar(0, index, 60 + 200 * index, 260 + 200 * index, TOP, TOP + 4 * SPACE, tokens)


def _tree(*bars, time=(4, 4)):
    said = "".join(
        f'<measure number="{n}">' + (
            f"<attributes><divisions>4</divisions><time><beats>{time[0]}</beats>"
            f"<beat-type>{time[1]}</beat-type></time></attributes>" if n == 1 else "")
        + body + "</measure>" for n, body in enumerate(bars, 1))
    return ET.ElementTree(ET.fromstring(
        f'<score-partwise><part-list><score-part id="P1"/></part-list>'
        f'<part id="P1">{said}</part></score-partwise>'))


def _note(kind, ticks, step="B", more="", chord=False):
    return (f'<note>{"<chord/>" if chord else ""}<pitch><step>{step}</step><octave>4</octave></pitch>'
            f"<duration>{ticks}</duration><voice>1</voice><type>{kind}</type>{more}</note>")


def _rolled(strokes, kind="single"):
    return f'<notations><ornaments><tremolo type="{kind}">{strokes}</tremolo></ornaments></notations>'


def _marks(tree):
    return [(t.get("type"), t.text) for t in tree.iter("tremolo")]


SPANS = [SimpleNamespace(page=1, first_measure=0, measures=2)]


@pytest.fixture
def write(monkeypatch):
    def run(tree, layer, bars, between=False):
        monkeypatch.setattr(places, "on_page", lambda *_args: bars)
        if between:
            return drawn_rolls.write_between(tree, SPANS, {}, {1: layer})
        return drawn_rolls.write(tree, SPANS, {}, {1: layer}, _look(layer))
    return run


def _layer(glyphs=(), strokes=(), slabs=()):
    return vector.Layer(list(glyphs), [*_staff(), *strokes], [], 1.0, list(slabs))


def test_three_strokes_over_a_whole_note_are_written_on_it(write):
    tree = _tree(_note("whole", 16))
    layer = _layer([*_strokes(150, 75, 3), _glyph(HEAD, 143, 120)])
    found = write(tree, layer, [_bar(0, [_token("note_whole", 150, 120)])])
    assert _marks(tree) == [("single", "3")]
    assert [f["resolved"] for f in found] == [drawn_rolls.ROLLS_DRAWN]


def test_a_roll_under_its_whole_note_is_that_notes_too(write):
    tree = _tree(_note("whole", 16))
    layer = _layer(_strokes(150, 142, 2))
    write(tree, layer, [_bar(0, [_token("note_whole", 150, 120)])])
    assert _marks(tree) == [("single", "2")]


def test_strokes_as_near_to_a_head_over_them_as_to_one_under_are_neithers():
    sign = drawn_rolls.Sign(150, 110, 124, 3)
    over = _token("note_whole", 150, 95)
    under = _token("note_whole", 150, 139)
    bar = _bar(0, [over, under])
    assert drawn_rolls.head_of(sign, [(bar, over), (bar, under)], SPACE) is None
    assert drawn_rolls.head_of(sign, [(bar, under)], SPACE) == (bar, under)


def test_filled_bars_across_a_stem_are_a_roll_and_a_piece_of_a_beam_is_not(write):
    tree = _tree(_note("quarter", 4) + _note("quarter", 4))
    slabs = [vector.Slab(150, 160, 90 + k * 8, 88 + k * 8, 4) for k in range(2)]
    broken = vector.Slab(255, 265, 85, 85, 4)            # ends at the second stem
    layer = _layer([], [_stem(155, 85, 120), _stem(255, 85, 120)], [*slabs, broken])
    bar = _bar(0, [_token("note_quarter", 148, 120), _token("note_quarter", 248, 120)])
    write(tree, layer, [bar])
    notes = tree.findall(".//note")
    assert [len(list(n.iter("tremolo"))) for n in notes] == [1, 0]
    assert _marks(tree) == [("single", "2")]


def test_a_z_across_a_stem_is_an_unmeasured_roll_and_not_two_strokes(write):
    tree = _tree(_note("quarter", 4, more=_rolled(2)))
    layer = _layer([_glyph(ZED, 148, 140), _glyph(HEAD, 155, 115)], [_stem(155, 115, 150)])
    found = write(tree, layer, [_bar(0, [_token("note_quarter", 162, 115)])])
    assert _marks(tree) == [("unmeasured", "0")]
    assert "the reading had 2 strokes" in found[0]["detail"]


def test_a_character_stacked_like_strokes_that_is_no_bar_is_no_roll(write):
    tree = _tree(_note("whole", 16))
    wave = ("Music", 0x220f)                              # drawn as nothing: no bars in its ink
    layer = _layer(_strokes(150, 75, 4, key=wave))
    assert write(tree, layer, [_bar(0, [_token("note_whole", 150, 120)])]) == []
    assert _marks(tree) == []


def test_a_chord_is_marked_once_on_its_first_note(write):
    tree = _tree(_note("whole", 16, "G") + _note("whole", 16, "B", chord=True))
    layer = _layer(_strokes(150, 75, 3))
    write(tree, layer, [_bar(0, [_token("note_whole", 150, 130, pos=0),
                                 _token("note_whole", 150, 120, pos=2)])])
    assert [len(list(n.iter("tremolo"))) for n in tree.findall(".//note")] == [1, 0]


def test_a_roll_that_is_right_already_says_nothing(write):
    tree = _tree(_note("whole", 16, more=_rolled(3)))
    layer = _layer(_strokes(150, 75, 3))
    assert write(tree, layer, [_bar(0, [_token("note_whole", 150, 120)])]) == []


def test_a_roll_on_a_head_the_file_has_no_note_for_is_an_open_doubt(write):
    tree = _tree("<note><rest/><duration>16</duration><voice>1</voice></note>")
    layer = _layer(_strokes(150, 75, 3))
    found = write(tree, layer, [_bar(0, [_token("note_whole", 150, 120)])])
    assert _marks(tree) == []
    assert [(f["kind"], f["resolved"], f["measure"]) for f in found] == [("roll-not-written", "", 0)]


def test_a_mark_the_page_does_not_draw_goes_only_where_most_are_drawn(write):
    def bars(count):
        return [_bar(k, [_token("note_whole", 150 + 200 * k, 120)]) for k in range(count)]
    for drawn, left in ((5, 5), (1, 2)):
        tree = _tree(*[_note("whole", 16, more=_rolled(3))] * (drawn + 1))
        layer = _layer([g for k in range(drawn) for g in _strokes(150 + 200 * k, 75, 3)])
        SPANS[0].measures = drawn + 1
        write(tree, layer, bars(drawn + 1))
        assert len(_marks(tree)) == left


def _pair(*heads, slabs, more="", time=(4, 4)):
    tree = _tree(_note("quarter", 4) + _note(heads[0], 8) + _note(heads[1], 8) + more, time=time)
    tokens = [_token("note_quarter", 80, 120), _token(f"note_{heads[0]}", 130, 120),
              _token(f"note_{heads[1]}", 200, 120), _token("rest_quarter", 240, 120)]
    return tree, _layer(slabs=slabs), [_bar(0, tokens)]


BARS = [vector.Slab(145, 190, 112 + 7 * k, 110 + 7 * k, 4) for k in range(3)]
REST = "<note><rest/><duration>4</duration><voice>1</voice><type>quarter</type></note>"


def test_two_half_notes_with_bars_between_them_share_one_half_notes_time(write):
    tree, layer, bars = _pair("half", "half", slabs=BARS, more=REST)
    found = write(tree, layer, bars, between=True)
    assert [f["resolved"] for f in found] == [drawn_rolls.PAIR_DRAWN]
    assert _marks(tree) == [("start", "3"), ("stop", "3")]
    assert [n.findtext("duration") for n in tree.findall(".//note")] == ["4", "4", "4", "4"]
    second = tree.findall(".//note")[1]
    assert second.findtext("type") == "half"
    assert [c.tag for c in second][-3:] == ["type", "time-modification", "notations"]


def test_a_pair_whose_bar_already_adds_up_is_left_and_is_a_doubt(write):
    tree, layer, bars = _pair("half", "half", slabs=BARS, more=REST, time=(6, 4))
    found = write(tree, layer, bars, between=True)
    assert [(f["kind"], f["resolved"]) for f in found] == [("roll-not-written", "")]
    assert _marks(tree) == []


def test_an_open_doubt_of_the_pictures_reader_is_answered_by_the_rolls_written():
    doubt = SimpleNamespace(kind="roll-not-written", resolved="", page=1, measure=4)
    written = {"page": 1, "measure": 4, "kind": drawn_rolls.KIND, "resolved": drawn_rolls.ROLLS_DRAWN}
    left = {"page": 1, "measure": 4, "kind": "roll-not-written", "resolved": ""}
    assert drawn_rolls.answered(doubt, [written])
    assert not drawn_rolls.answered(doubt, [written, left])
    assert not drawn_rolls.answered(doubt, [{**written, "measure": 5}])


def test_a_z_is_two_bars_with_a_slant_between_them_and_two_strokes_have_none():
    layer = _layer([_glyph(ZED, 148, 240)], [_stem(155, 215, 250)])
    zed = _look(layer)(1, 140, 220, 170, 252)
    assert drawn_rolls.buzz(zed, 15 * ZOOM, SPACE * ZOOM)
    two = zed.copy()
    two[int(10.5 * ZOOM):int(19.5 * ZOOM)] = 255
    assert not drawn_rolls.buzz(two, 15 * ZOOM, SPACE * ZOOM)


def test_a_stroke_turned_with_its_groups_beam_is_a_slab():
    """LilyPond turns the strokes on a beamed note with the beam, ends and
    all.  Not seen as one, a real roll was taken out of an engraved bar."""
    bar = vector.slab([(8, 0), (62, 12), (54, 38), (0, 26)])
    assert (bar.x0, bar.x1, bar.left, bar.right) == (4, 58, 13, 25)
    assert 25 < bar.thick < 30
    assert vector.slab([(20, 0), (62, 12), (42, 38), (0, 26)]) is None      # leans too far


def test_four_corners_with_upright_ends_are_a_slab_and_others_are_not():
    bar = vector.slab([(0, 10), (12, 7), (12, 11), (0, 14)])
    assert (bar.x0, bar.x1, bar.left, bar.right, bar.thick) == (0, 12, 12, 9, 4)
    assert vector.slab([(0, 0), (12, 4), (14, 11), (1, 14)]) is None
    assert vector.slab([(0, 0), (12, 4), (14, 11)]) is None


def test_a_character_of_two_strokes_is_the_same_roll_wherever_it_stands(write):
    """2027-01-01: counted from the picture note by note, the one character a
    part draws its rolls with was two strokes on five notes and one on two."""
    tree = _tree(_note("quarter", 4, more=_rolled(1)) + _note("quarter", 4, more=_rolled(2)))
    heads = [(150, 135), (200, 135)]
    layer = _layer([*(_glyph(TWO, x + 7 - 0.75 * SPACE, y - 14) for x, y in heads),
                    *(_glyph(HEAD, x - 6, y) for x, y in heads)],
                   [_stem(x + 7, 100, 135) for x, _y in heads], [vector.Slab(157, 207, 102, 102, 5)])
    write(tree, layer, [_bar(0, [_token("note_quarter", x, y) for x, y in heads])])
    assert _marks(tree) == [("single", "2"), ("single", "2")]
