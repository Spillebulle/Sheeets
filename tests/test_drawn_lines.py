"""Barlines that are not plain, hairpins cut short by a dynamic, the small
circle of niente, and a line's first bar with no barline of its own: each on
a page drawn here as lines and characters (`vector.Layer`), no PDF."""
from __future__ import annotations

from xml.etree import ElementTree as ET

import numpy as np

from sheeets import drawn, drawn_lines, places, vector
from sheeets.transcribe import PageRead

TOP, BOTTOM, BAR, LEFT = 100.0, 156.0, 400.0, 200.0         # a space is 14
SCALE = 300 / 72


def _layer(*things):
    layer = vector.Layer(scale=SCALE)
    for thing in things:
        {vector.Box: layer.boxes, vector.Stroke: layer.strokes,
         vector.Glyph: layer.glyphs, vector.Slab: layer.slabs}[type(thing)].append(thing)
    return layer


def _line(x, top=TOP, bottom=BOTTOM, width=2.0):
    return vector.Stroke(x, top, x, bottom, width)


def _styles(layer):
    return [(round(x), style) for x, _top, _bottom, style in drawn_lines.endings(layer)]


def test_a_thin_line_and_a_thick_one_are_a_final_barline_and_the_other_way_round_not():
    assert _styles(_layer(_line(590), _line(600, width=7))) == [(600, "light-heavy")]
    assert _styles(_layer(_line(590, width=7), _line(600))) == []


def test_a_thin_and_a_thick_line_after_dots_are_a_repeat_and_not_a_final_barline():
    dots = [vector.Glyph("Music", 0x2e, 575, y, 56.0, 580) for y in (121, 135)]
    assert _styles(_layer(_line(590), _line(600, width=7), *dots)) == []


def test_a_double_barline_on_one_line_is_told_from_a_thick_rests_end_beside_a_barline():
    """On a drawn part a one-line barline is 6.7 points tall and so is the end
    stroke of a rest of several bars: the double barline's lines stand 1.8
    points apart, the rest's end 3.5 from the barline after it."""
    short = dict(top=114.0, bottom=142.0)
    assert _styles(_layer(_line(600, **short), _line(607.4, **short))) == [(607, "light-light")]
    assert _styles(_layer(_line(600, **short), _line(614.6, **short))) == []


def test_one_line_after_a_thick_rests_end_is_a_plain_barline():
    rest = vector.Slab(400, 592, 128, 128, 9)
    end = vector.Box(590, 114, 593, 142, True)
    layer = _layer(rest, end, _line(605))
    assert drawn_lines.plain_at(layer, 605, TOP, BOTTOM, 14)
    layer.strokes.append(_line(612))
    assert not drawn_lines.plain_at(layer, 605, TOP, BOTTOM, 14)


# ------------------------------------------------------------ in the file

QUARTERS = "".join("<note><unpitched><display-step>C</display-step><display-octave>5"
                   "</display-octave></unpitched><duration>4</duration><voice>1</voice>"
                   "<type>quarter</type></note>" for _ in range(4))


def _score(*bars):
    body = "".join(f'<measure number="{n}">{bar}</measure>' for n, bar in enumerate(bars, 1))
    return ET.ElementTree(ET.fromstring(
        '<score-partwise><part-list><score-part id="P1"/></part-list><part id="P1">'
        + body + "</part></score-partwise>"))


def _sign(kind, x, y, width=16.0, height=14.0):
    return {"cls": {"v": kind, "det": kind}, "real": {"p": 1.0, "det": 1.0}, "grace": {"v": "none"},
            "box": [x - width / 2, y - height / 2, x + width / 2, y + height / 2]}


def _bars(count):
    return [places.Bar(0, n, LEFT + n * BAR, LEFT + (n + 1) * BAR, TOP, BOTTOM,
                       [_sign("note_quarter", LEFT + n * BAR + 50 + 85 * k, 128) for k in range(4)])
            for n in range(count)]


def _spans(count):
    return [PageRead(page=1, first_measure=0, measures=count, parts=1)]


def _written(tree):
    return [m.findtext("barline/bar-style") for m in tree.getroot().find("part")]


def test_a_final_barline_is_written_though_no_detection_of_a_double_one_vouches(monkeypatch):
    monkeypatch.setattr(places, "on_page", lambda *_args: _bars(2))
    layer = _layer(_line(LEFT + 2 * BAR - 8), _line(LEFT + 2 * BAR, width=7))
    tree = _score(QUARTERS, QUARTERS)
    found = drawn.write_barlines(tree, _spans(2), {}, {1: layer}, {1: []})
    assert _written(tree) == [None, "light-heavy"]
    assert "a final barline at the end of bar 2 (was plain)" in found[0]["detail"]


def test_a_double_barline_the_page_draws_as_one_line_is_made_plain(monkeypatch):
    monkeypatch.setattr(places, "on_page", lambda *_args: _bars(2))
    double = '<barline location="right"><bar-style>light-light</bar-style></barline>'
    layer = _layer(_line(LEFT + BAR), _line(LEFT + 2 * BAR - 8), _line(LEFT + 2 * BAR))
    box = ("barLine_double", [LEFT + 2 * BAR - 12, TOP, LEFT + 2 * BAR + 4, BOTTOM])
    tree = _score(QUARTERS + double, QUARTERS + double)
    drawn.write_barlines(tree, _spans(2), {}, {1: layer}, {1: [box]})
    assert _written(tree) == ["regular", "light-light"]


# ------------------------------------------------------------ hairpins


def _hairpin(x0, x1, y, left, right):
    return [vector.Stroke(x0, y - left / 2, x1, y - right / 2, 2.0),
            vector.Stroke(x0, y + left / 2, x1, y + right / 2, 2.0)]


def test_a_hairpin_whose_tip_a_dynamic_hides_is_its_own_and_starts_where_its_lines_meet():
    """On a drawn part twice: three points of a crescendo between a ppp and
    the barline, already open, right of another crescendo on that line."""
    layer = _layer(*_hairpin(300, 700, 300, 0, 20), *_hairpin(900, 912, 300, 10, 14.5))
    found = drawn.hairpins({1: layer})
    assert [(h.pieces, round(h.start[1])) for h in found] == [(1, 300), (1, 873)]


def test_a_short_open_pair_is_no_hairpin_where_no_longer_one_has_its_pen():
    layer = _layer(*_hairpin(900, 912, 300, 10, 14.5))
    assert drawn.hairpin_pieces(layer) == []


def _ringed(x, y, radius=4.5):
    """`look` for a page that is white but for a ring, four pixels to one."""
    def look(_page, x0, y0, x1, y1):
        ys, xs = np.mgrid[y0:y1:0.25, x0:x1:0.25]
        away = np.hypot(xs - x, ys - y)
        return np.where(abs(away - radius) < 1, 0, 255).astype(np.uint8)
    return look


def test_a_ring_that_stands_only_at_a_hairpins_tip_is_niente():
    ring = vector.Glyph("Music", 0xe000, 284, 300, 56.0, 300)
    drawn_ = {1: _layer(ring)}
    tips = [(1, 298.0, 300.0, True), (1, 700.0, 300.0, True)]
    assert drawn_lines.rings(drawn_, tips, {1: 14.0}, _ringed(292, 300)) == {0}
    assert drawn_lines.rings(drawn_, tips, {1: 14.0}, _ringed(500, 300)) == set()
    drawn_[1].glyphs.append(vector.Glyph("Music", 0xe000, 500, 120, 56.0, 516))   # and elsewhere
    assert drawn_lines.rings(drawn_, tips, {1: 14.0}, _ringed(292, 300)) == set()


def test_a_hairpin_from_nothing_is_written_as_one(monkeypatch):
    monkeypatch.setattr(places, "on_page", lambda *_args: _bars(1))
    layer = _layer(*_hairpin(300, 500, 200, 0, 20), vector.Glyph("Music", 0xe000, 284, 200, 56.0, 300))
    tree = _score(QUARTERS)
    found = drawn.write_hairpins(tree, _spans(1), {}, {1: layer},
                                 {1: [("hairpin_cres", [300, 190, 500, 210])]}, _ringed(292, 200))
    wedge = next(tree.iter("wedge"))
    assert (wedge.get("type"), wedge.get("niente")) == ("crescendo", "yes")
    assert "from nothing" in found[0]["detail"]


# ------------------------------------------------------------ where a bar is


def test_a_lines_first_bar_with_no_barline_of_its_own_runs_to_the_bar_after_it():
    """The line of a drawn part that goes from five lines to one closes its
    first bar with a short double barline the detector missed; the hairpin
    under it was put in the next bar and its roll was not written."""
    by_bar = {(0, n): bar.tokens for n, bar in enumerate(_bars(3))}
    reading = {"tokens": {str(n): {"cls": {"v": "measure", "det": "measure"}, "real": {"p": 1.0},
                                   "box": [LEFT + n * BAR, TOP, LEFT + (n + 1) * BAR, BOTTOM]}
                          for n in (1, 2)}}
    found = places.bars(reading, by_bar)
    assert [(bar.index, bar.x0, bar.x1) for bar in found] == [
        (0, 242.0, 600.0), (1, 600.0, 1000.0), (2, 1000.0, 1400.0)]


def test_a_bar_whose_signs_are_on_another_line_is_not_placed_before_the_next():
    bars = _bars(2)
    bars[0].tokens = [_sign("note_quarter", 300, 428)]
    reading = {"tokens": {"0": {"cls": {"v": "measure", "det": "measure"}, "real": {"p": 1.0},
                                "box": [LEFT + BAR, TOP, LEFT + 2 * BAR, BOTTOM]}}}
    found = places.bars(reading, {(0, n): bar.tokens for n, bar in enumerate(bars)})
    assert [bar.index for bar in found] == [1]


def test_a_double_barline_on_the_first_measure_of_a_rest_is_made_plain(monkeypatch):
    """A rest of several bars was written as one bar whose barline the
    detector boxed as a double one (the rest's end and the line after it);
    made several measures, the double barline stood inside the rest."""
    bars = _bars(3)
    bars[1].x1 = bars[2].x1
    monkeypatch.setattr(places, "on_page", lambda *_args: bars[:2])
    rest = ("<attributes><measure-style><multiple-rest>2</multiple-rest></measure-style></attributes>"
            '<barline location="right"><bar-style>light-light</bar-style></barline>')
    layer = _layer(_line(LEFT + BAR - 8), _line(LEFT + BAR), _line(LEFT + 3 * BAR))
    box = ("barLine_double", [LEFT + BAR - 12, TOP, LEFT + BAR + 4, BOTTOM])
    tree = _score(QUARTERS, rest, "")
    drawn.write_barlines(tree, _spans(3), {}, {1: layer}, {1: [box]})
    assert _written(tree) == ["light-light", "regular", None]


def test_a_hairpin_in_a_bar_of_two_voices_starts_at_the_sign_over_its_tip():
    """A bar of two voices has more notes than places on the page (two signs
    at one time stand at one place), and the hairpin under its last note was
    started at the end of the bar and drew nothing."""
    def note(kind, ticks, voice, rest=False):
        what = "<rest/>" if rest else ("<unpitched><display-step>C</display-step><display-octave>5"
                                       "</display-octave></unpitched>")
        return f"<note>{what}<duration>{ticks}</duration><voice>{voice}</voice><type>{kind}</type></note>"
    tree = _score(note("quarter", 4, 1) + note("whole", 16, 1) + "<backup><duration>20</duration></backup>"
                  + note("quarter", 4, 2) + note("quarter", 4, 2, True) + note("half", 8, 2, True))
    measure = tree.getroot().find("part/measure")
    bar = _bars(1)[0]
    bar.tokens = [_sign("note_quarter", 250, 120), _sign("note_quarter", 250, 150),
                  _sign("rest_quarter", 344, 150), _sign("note_whole", 350, 120, width=24),
                  _sign("rest_half", 430, 150)]
    assert drawn.slot(measure, 1, bar, 370.0, 21.0) is measure.findall("note")[1]
    assert drawn.slot(measure, 1, bar, 450.0, 7.0) is None


def test_a_hairpin_close_after_a_dynamic_starts_at_the_note_the_dynamic_is_under(monkeypatch):
    """On a drawn part 18 hairpins of 53 started one note late: the tip of a
    crescendo after `pp` stands past the note the `pp` is under."""
    bars = _bars(1)
    bars[0].tokens.append(_sign("dynam_pp", 340, 200, width=46))       # under the second note
    monkeypatch.setattr(places, "on_page", lambda *_args: bars)
    tree = _score(QUARTERS)
    drawn.write_hairpins(tree, _spans(1), {}, {1: _layer(*_hairpin(372, 520, 200, 0, 20))},
                         {1: [("hairpin_cres", [372, 190, 520, 210])]})
    measure = tree.getroot().find("part/measure")
    before = [c.tag for c in list(measure)[:next(k for k, c in enumerate(measure)
                                                 if c.find(".//wedge") is not None)]]
    assert before == ["note"]


def test_a_hairpin_to_the_end_of_a_bar_stops_after_the_voice_that_goes_furthest():
    """Bar 55 of a drawn part: a rolled whole note in one voice, and a second
    voice written after it that stops at the first beat.  The hairpin under
    the whole note was stopped there, before it began."""
    sound = "<note><rest/><duration>{}</duration><voice>{}</voice></note>"
    tree = _score(sound.format(4, 1) + sound.format(16, 1)
                  + "<backup><duration>20</duration></backup>" + sound.format(4, 2)
                  + '<barline location="right"><bar-style>light-light</bar-style></barline>')
    measure = tree.getroot().find("part/measure")
    stop = ET.Element("direction")
    drawn._put(measure, None, stop)
    tags = [c.tag for c in measure if c.tag != "attributes"]
    assert tags == ["note", "note", "direction", "backup", "note", "barline"]
