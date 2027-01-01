"""Noteheads read off the page: the shape of each head the first engine boxed.

No engine and no scan here: the page is drawn in each test (a white array,
staff lines, a head of a known shape in a known box) and the MusicXML and the
`.reading.json` tokens are built as Copisteria writes them.  Every count in a
docstring is from `NOTES.md`, "Noteheads read off the page (2026-11-14)".
"""

import copy
from xml.etree import ElementTree as ET

import numpy as np

from sheeets import noteheads, notes
from sheeets.transcribe import PageRead

W, H = 28, 24          # a head's box, as the detector draws one on a 300 dpi page
GAP = 25               # between staff lines


def _page(width=600, height=200, lines=(50, 75, 100, 125, 150)):
    page = np.full((height, width), 255, np.uint8)
    for y in lines:
        page[y - 1:y + 2, :] = 0
    return page


def _box(x, y):
    return [x - W / 2, y - H / 2, x + W / 2, y + H / 2]


def _cross(page, x, y, thick=3.5):
    """Two strokes corner to corner, as an engraved x-notehead."""
    x1, y1, x2, y2 = _box(x, y)
    yy, xx = np.mgrid[0:page.shape[0], 0:page.shape[1]]
    inside = (xx >= x1 + 1) & (xx <= x2 - 1) & (yy >= y1 + 1) & (yy <= y2 - 1)
    u = (xx - x) / (W / 2 - 2)
    v = (yy - y) / (H / 2 - 2)
    scale = (W / 2 - 2)
    page[inside & ((abs(u - v) * scale < thick) | (abs(u + v) * scale < thick))] = 0


def _round(page, x, y, hollow=False):
    """A filled (or hollow) ellipse tilted up to the right, as an ordinary head."""
    yy, xx = np.mgrid[0:page.shape[0], 0:page.shape[1]]
    dx, dy = xx - x, yy - y
    c, s = np.cos(0.45), np.sin(0.45)
    a, b = dx * c - dy * s, dx * s + dy * c
    outer = (a / (W / 2 + 1)) ** 2 + (b / (H / 2.4)) ** 2 <= 1
    if hollow:
        inner = (a / (W / 2 - 3)) ** 2 + (b / (H / 2.4 - 4)) ** 2 <= 1
        page[outer & ~inner] = 0
    else:
        page[outer] = 0


def _triangle(page, x, y):
    """Filled, pointing right: a stroke down the left side, a point at the right."""
    x1, y1, x2, y2 = _box(x, y)
    yy, xx = np.mgrid[0:page.shape[0], 0:page.shape[1]]
    t = (xx - x1) / (x2 - x1)
    page[(t >= 0) & (t <= 1) & (abs(yy - y) <= (1 - t) * H / 2)] = 0


# ------------------------------------------------------------ the reader


def test_a_cross_is_told_from_a_round_head_by_the_white_between_its_arms():
    """An x has ink in its four corners and none above and below its middle;
    an ordinary head the other way about.  On the 43 engraved percussion
    pieces, of the black heads paired with a key's note: 1,419 of 1,430
    crosses read as crosses clean and 1,419 photocopied, and none of 14,606 /
    14,647 ordinary heads (pitched pieces among them) read as a cross."""
    page = _page()
    _cross(page, 100, 75)
    _round(page, 200, 75)
    _cross(page, 300, 87)          # in a space
    _round(page, 400, 87)
    assert noteheads.shape(page, _box(100, 75), "eighth") == noteheads.CROSS
    assert noteheads.shape(page, _box(200, 75), "eighth") == noteheads.ROUND
    assert noteheads.shape(page, _box(300, 87), "quarter") == noteheads.CROSS
    assert noteheads.shape(page, _box(400, 87), "16th") == noteheads.ROUND


def test_a_hollow_head_is_not_judged():
    """A half or whole note on a line has the line through its hole, and four
    whole notes of the marimba pieces read as crosses that way; the reader
    judges black heads only (quarter and shorter)."""
    page = _page()
    _round(page, 100, 75, hollow=True)
    _cross(page, 200, 75)
    assert noteheads.shape(page, _box(100, 75), "half") is None
    assert noteheads.shape(page, _box(200, 75), "whole") is None


def test_a_black_head_that_is_neither_round_nor_a_cross_is_another_shape():
    """The triangles and diamonds of two kit pieces (20 and 30 heads) are
    black, with white in two or three of the corners and ink above and below
    the middle; none of them is read as a cross."""
    page = _page()
    _triangle(page, 100, 87)
    assert noteheads.shape(page, _box(100, 87), "eighth") == noteheads.OTHER


def _down(page, x, y, right_angle=False):
    """Filled, point down: ink widest at the top.  `right_angle`: flat top,
    upright right side, the left side running down to a point at the bottom
    right, as the tambourine head of the fleet's drum-kit part is printed."""
    x1, y1, x2, y2 = _box(x, y)
    yy, xx = np.mgrid[0:page.shape[0], 0:page.shape[1]]
    t = (yy - y1) / (y2 - y1)
    if right_angle:
        page[(t >= 0) & (t <= 1) & (xx >= x1 - 2 + t * (x2 - x1 + 2)) & (xx <= x2)] = 0
    else:
        page[(t >= 0) & (t <= 1) & (abs(xx - x) <= (1 - t) * (x2 - x1) / 2)] = 0


def test_a_thin_cross_is_a_cross():
    """A publisher's crosses are thin strokes: on the fleet's born-digital
    drum-kit part their corners measure 0.29 to 0.55 and the top right under
    0.45, so 434 of its 443 crosses (looked at by eye) came out "another
    shape".  Thin, the strokes still leave the middle above and below white
    and reach all four corners about evenly, which nothing else black does:
    with that as a second way to be a cross, 434 of 443 read as crosses (the
    other 9 are hollow squares), none of its 557 triangles or 555 ordinary
    heads, and on the 43 tuning pieces 1,419 / 1,420 of 1,422 crosses clean
    / photocopied, no ordinary head, triangle or diamond."""
    page = _page()
    _cross(page, 100, 75, thick=1.8)
    _cross(page, 300, 87, thick=1.8)
    assert noteheads.shape(page, _box(100, 75), "16th") == noteheads.CROSS
    assert noteheads.shape(page, _box(300, 87), "eighth") == noteheads.CROSS


def _hair(page, x, y, slash=False, short=3):
    """Strokes two pixels thick that end `short` of the box's corners; a
    slash is the rising one alone."""
    x1, y1, x2, y2 = (int(v) for v in _box(x, y))
    for k in range(x1 + short, x2 - short):
        up = y2 - (k - x1) * H / W
        for c in (up,) if slash else (up, y1 + (k - x1) * H / W):
            page[int(c) - 1:int(c) + 1, k] = 0


def test_hair_strokes_that_end_before_the_corners_are_a_cross():
    """Four drawn kit parts print crosses this thin.  235 heads read as
    "neither ordinary nor a cross", or went through as ordinary ones with a
    question nobody could tell from the others; each one looked at was a
    cross (2027-01-01)."""
    page = _page()
    _hair(page, 100, 87)
    _hair(page, 200, 75)
    found = noteheads.features(page, _box(100, 87))
    assert min(found[k] for k in ("tl", "tr", "bl", "br")) < .3
    assert noteheads.shape(page, _box(100, 87), "eighth") == noteheads.CROSS
    assert noteheads.shape(page, _box(200, 75), "eighth") == noteheads.CROSS


def test_a_slash_is_not_a_cross():
    """The head of a rhythm to improvise on has one of a cross's two strokes."""
    page = _page()
    _hair(page, 100, 87, slash=True, short=0)
    assert noteheads.shape(page, _box(100, 87), "quarter") == noteheads.OTHER


def test_a_triangle_pointing_down_is_told_by_its_ink_widest_at_the_top():
    """Ink across the top and little at the bottom, and both top corners
    inked (a tilted ellipse leaves its top left white): on the drum-kit
    part 538 of 561 heads on the tambourine line, all triangles by eye
    but 3 round heads and 5 boxes over two heads, none of the 555 ordinary
    heads or 443 crosses; on the 43 tuning pieces nothing of 30,000 ordinary
    heads and crosses, nor their 20 triangles (which point sideways) or 30
    diamonds; 2 grey heads of the photographed part matched until both top
    corners were asked for."""
    page = _page()
    _down(page, 100, 75)
    _down(page, 200, 87)
    _down(page, 300, 75, right_angle=True)
    _down(page, 400, 87, right_angle=True)
    for x, y in ((100, 75), (200, 87), (300, 75), (400, 87)):
        assert noteheads.shape(page, _box(x, y), "16th") == noteheads.TRIANGLE, (x, y)
    _triangle(page, 500, 87)          # pointing sideways: another shape still
    assert noteheads.shape(page, _box(500, 87), "16th") == noteheads.OTHER


def test_a_head_whose_box_runs_off_the_page_is_not_judged():
    page = _page()
    assert noteheads.shape(page, [-5, 10, 20, 34], "eighth") is None
    assert noteheads.shape(page, [590, 10, 615, 34], "eighth") is None


# ------------------------------------------------------------ the rule


def _drum(step, octave, head=None, duration=2, value="eighth"):
    return (f"<note><unpitched><display-step>{step}</display-step><display-octave>{octave}"
            f"</display-octave></unpitched><duration>{duration}</duration><voice>1</voice>"
            f"<type>{value}</type>" + (f"<notehead>{head}</notehead>" if head else "") + "</note>")


def _score(*measures, clef="<clef><sign>percussion</sign></clef>"):
    inner = []
    for i, content in enumerate(measures):
        head = (f"<attributes><divisions>4</divisions>{clef}"
                "<time><beats>4</beats><beat-type>4</beat-type></time></attributes>"
                if i == 0 else "")
        inner.append(f'<measure number="{i + 1}">{head}{content}</measure>')
    return ET.ElementTree(ET.fromstring(
        '<score-partwise version="4.0"><part-list><score-part id="P1"><part-name>P1'
        '</part-name></score-part></part-list><part id="P1">' + "".join(inner)
        + "</part></score-partwise>"))


def _token(x, pos, value="eighth"):
    """A head the first engine read: `pos` steps above the bottom line."""
    y = 150 - pos * GAP / 2
    return {"real": {"det": 1.0, "p": 1.0},
            "cls": {"v": f"note_{value}", "p": 1.0, "det": f"note_{value}"},
            "dots": {"v": 0}, "pos": {"v": pos}, "voice": {"v": 1}, "grace": {"v": "none"},
            "box": _box(x, y)}


def _reading(*bars):
    tokens, i = {}, 0
    for b, bar in enumerate(bars):
        tokens[str(i)] = {"cls": {"v": "measure", "det": "measure"},
                          "clef": {"v": "perc" if b == 0 else None}}
        i += 1
        for token in bar:
            tokens[str(i)] = token
            i += 1
    return {"tokens": tokens, "staves": 1, "systems": 1}


def _spans(count):
    return [PageRead(page=1, first_measure=0, measures=count, parts=1)]


def _heads(tree):
    return [(n.findtext("notehead") or "normal") for n in tree.iter("note")
            if n.find("rest") is None]


# A bar of four eighths and a half rest: G5 (pos 9) crossed, C5 (pos 5) round, twice.
_BAR = [(60, 9, "x"), (110, 5, "o"), (160, 9, "x"), (210, 5, "o")]


def _drawn(bars, shapes=None):
    page = _page(width=120 + 260 * len(bars), height=200)
    for b, bar in enumerate(bars):
        for x, pos, what in bar:
            draw = shapes or (_cross if what == "x" else _round)
            draw(page, x + 260 * b, 150 - pos * GAP / 2)
    return page


def _tokens(bars):
    return [[_token(x + 260 * b, pos) for x, pos, _what in bar] for b, bar in enumerate(bars)]


def _plain_bar(heads=("", "", "", "")):
    steps = [("G", 5), ("C", 5), ("G", 5), ("C", 5)]
    return "".join(_drum(s, o, h or None) for (s, o), h in zip(steps, heads)) \
        + "<note><rest/><duration>8</duration><voice>1</voice></note>"


def test_a_cross_the_page_prints_is_written_where_the_second_engine_read_crosses_on_that_line():
    """The page's crosses on a line Audiveris also read crosses on, anywhere
    in the piece: written, and listed as resolved with what the file held.
    On the 43 tuning pieces 18 such heads clean and 16 photocopied, every
    one a cross in the key."""
    tree = _score(_plain_bar())
    other = _score(_plain_bar(("x", "", "", "")))
    found = noteheads.as_printed(tree, _spans(1), {1: _reading(*_tokens([_BAR]))},
                                 {1: _drawn([_BAR])}, other)
    assert _heads(tree) == ["x", "normal", "x", "normal"]
    (doubt,) = found
    assert doubt["kind"] == noteheads.WRITTEN and doubt["resolved"]
    assert doubt["measure"] == 0 and doubt["part"] == "P1"
    assert "G5@0" in doubt["detail"] and "G5@1" in doubt["detail"]


def test_a_cross_is_written_where_other_notes_on_that_line_of_a_percussion_staff_are_crosses():
    """No second engine, or one that read nothing on that line: the file's own
    crosses on that line of a percussion staff (copied before from the second
    engine) are the witness.  37 and 32 heads, all crosses in the key."""
    tree = _score(_plain_bar(("x", "", "", "")), _plain_bar())
    bars = [_BAR, _BAR]
    found = noteheads.as_printed(tree, _spans(2), {1: _reading(*_tokens(bars))},
                                 {1: _drawn(bars)}, None)
    assert _heads(tree) == ["x", "normal", "x", "normal"] * 2
    assert [d["measure"] for d in found] == [0, 1]
    assert all(d["kind"] == noteheads.WRITTEN for d in found)


def test_a_cross_no_second_witness_confirms_is_a_doubt_and_the_file_keeps_its_head():
    """A snare part's cross-sticks on the snare line, where every other note
    is round and Audiveris read them round: 62 heads clean and 64
    photocopied, every one a cross in the key, and still not written:
    the reader alone is one witness."""
    tree = _score(_plain_bar())
    found = noteheads.as_printed(tree, _spans(1), {1: _reading(*_tokens([_BAR]))},
                                 {1: _drawn([_BAR])}, _score(_plain_bar()))
    assert _heads(tree) == ["normal"] * 4
    (doubt,) = found
    assert doubt["kind"] == noteheads.UNSURE and not doubt["resolved"]
    assert doubt["suggestions"] and "x" in doubt["suggestions"][0]


def test_crosses_the_page_shows_again_and_again_need_no_second_engine():
    """The first engine has no cross of its own, so with the second engine left
    out a photocopied drum kit came out with every head round: 465 crosses of
    465 in one piece (2026-12-04).  Two on a line are still only a doubt.
    A second engine that read the page and saw none used to stop it; every
    head it stopped was a cross in the key (62 clean, 64 photocopied), so
    since 2027-01-01 it does not."""
    bars = [_BAR, _BAR]
    page = lambda n: ({1: _reading(*_tokens(bars[:n]))}, {1: _drawn(bars[:n])})
    two, four = _score(_plain_bar()), _score(_plain_bar(), _plain_bar())
    assert [d["kind"] for d in noteheads.as_printed(two, _spans(1), *page(1), None)] == [
        noteheads.UNSURE]
    found = noteheads.as_printed(four, _spans(2), *page(2), None)
    assert _heads(four) == ["x", "normal", "x", "normal"] * 2
    assert all(d["kind"] == noteheads.WRITTEN for d in found)
    denied = _score(_plain_bar(), _plain_bar())
    noteheads.as_printed(denied, _spans(2), *page(2), _score(_plain_bar(), _plain_bar()))
    assert _heads(denied) == ["x", "normal", "x", "normal"] * 2


def test_a_round_head_the_file_has_as_a_cross_is_a_doubt():
    """A cross copied from the second engine where the page prints a round
    head: 1 clean and 4 photocopied, each round in the key.  Said, not
    undone: the second engine is a witness too."""
    tree = _score(_plain_bar(("x", "x", "x", "")))
    found = noteheads.as_printed(tree, _spans(1), {1: _reading(*_tokens([_BAR]))},
                                 {1: _drawn([_BAR])}, None)
    assert _heads(tree) == ["x", "x", "x", "normal"]
    (doubt,) = found
    assert doubt["kind"] == noteheads.UNSURE and "C5@0.5" in doubt["detail"]


def test_nothing_but_the_head_changes():
    """Never the pitch, the line or the rhythm."""
    tree = _score(_plain_bar(("x", "", "", "")))
    before = [(e.onset, e.duration, e.pitch) for s in notes.staves(tree)
              for b in s.bars for e in b.events]
    noteheads.as_printed(tree, _spans(1), {1: _reading(*_tokens([_BAR]))},
                         {1: _drawn([_BAR])}, None)
    assert [(e.onset, e.duration, e.pitch) for s in notes.staves(tree)
            for b in s.bars for e in b.events] == before
    note = [n for n in tree.iter("note") if n.findtext("notehead") == "x"][1]
    assert [c.tag for c in note] == ["unpitched", "duration", "voice", "type", "notehead"]


def test_a_bar_whose_heads_do_not_pair_off_with_its_notes_is_left_alone():
    """A head read that the file has no note for (or the other way about)
    would put every later head on the wrong note of its line: the bar's
    heads must stand on exactly the lines of its notes, as many on each."""
    tree = _score(_plain_bar(("x", "", "", "")))
    extra = [*_BAR, (240, 9, "x")]
    found = noteheads.as_printed(tree, _spans(1), {1: _reading(*_tokens([extra]))},
                                 {1: _drawn([extra])}, None)
    assert _heads(tree) == ["x", "normal", "normal", "normal"] and found == []


def test_under_a_treble_clef_crosses_are_written_only_where_the_page_repeats_them():
    """Two scanned parts print whole lines of crosses under a treble clef (23
    and 31 heads), and a mallet part an echo in crosses.  The file's own
    crosses are no witness there and two on a line are a doubt; three are
    the page's own.  None of 14,606 ordinary heads of the tuning pieces read
    as a cross, and no wrong one was found on 101 pieces (2027-01-01)."""
    clef = "<clef><sign>G</sign><line>2</line></clef>"
    tree = _score(_plain_bar(("x", "", "", "")), clef=clef)
    found = noteheads.as_printed(tree, _spans(1), {1: _reading(*_tokens([_BAR]))},
                                 {1: _drawn([_BAR])}, None)
    assert _heads(tree) == ["x", "normal", "normal", "normal"]
    assert found and {d["kind"] for d in found} == {noteheads.UNSURE}
    tree, bars = _score(_plain_bar(), _plain_bar(), clef=clef), [_BAR, _BAR]
    found = noteheads.as_printed(tree, _spans(2), {1: _reading(*_tokens(bars))},
                                 {1: _drawn(bars)}, None)
    assert _heads(tree) == ["x", "normal", "x", "normal"] * 2
    assert {d["kind"] for d in found} == {noteheads.WRITTEN}


def test_a_black_head_of_another_shape_on_a_percussion_staff_is_a_doubt():
    """Triangles and diamonds: 38 of the 44 heads clean the reader called
    neither round nor a cross and the file had round were one or the other
    in the key.  On a pitched staff it says nothing (5 such heads clean and
    7 photocopied on pitched pieces were round)."""
    page = _drawn([_BAR], shapes=_triangle)
    reading = {1: _reading(*_tokens([_BAR]))}
    tree = _score(_plain_bar())
    (doubt,) = noteheads.as_printed(tree, _spans(1), reading, {1: page}, None)
    assert doubt["kind"] == noteheads.UNSURE and _heads(tree) == ["normal"] * 4
    pitched = _score(_plain_bar(), clef="<clef><sign>G</sign><line>2</line></clef>")
    assert noteheads.as_printed(pitched, _spans(1), reading, {1: page}, None) == []


def test_a_head_the_file_has_as_a_cross_is_not_said_to_be_another_shape():
    """A publisher's thin crosses measure about 0.35 in the corners, under
    the reader's 0.45, so they come out neither round nor a cross.  On the
    born-digital drum-kit part of the fleet that listed 131 heads the file
    already had as crosses (copied from the second engine) as "another
    shape": false alarms.  The file's cross has a witness; the reader's
    "another shape" cannot tell a thin cross from a triangle, so it says
    nothing there.  Round heads it calls another shape are still listed."""
    page = _drawn([_BAR], shapes=_triangle)
    reading = {1: _reading(*_tokens([_BAR]))}
    crossed = _score(_plain_bar(("x", "", "x", "")))
    (doubt,) = noteheads.as_printed(crossed, _spans(1), reading, {1: page}, None)
    assert "G5" not in doubt["detail"] and "C5@0.5" in doubt["detail"]
    allx = _score(_plain_bar(("x", "x", "x", "x")))
    assert noteheads.as_printed(allx, _spans(1), reading, {1: page}, None) == []


# The tambourine line: B4 (pos 4), four triangles, and a C5 round.
_TAMBOURINE = [(60, 4, "t"), (110, 5, "o"), (160, 4, "t"), (210, 5, "o")]


def _tambourine_bar(heads=("", "", "", "")):
    steps = [("B", 4), ("C", 5), ("B", 4), ("C", 5)]
    return "".join(_drum(s, o, h or None) for (s, o), h in zip(steps, heads)) \
        + "<note><rest/><duration>8</duration><voice>1</voice></note>"


def _tambourine_page(bars):
    page = _page(width=120 + 260 * len(bars), height=200)
    for b, bar in enumerate(bars):
        for x, pos, what in bar:
            (_down if what == "t" else _round)(page, x + 260 * b, 150 - pos * GAP / 2)
    return page


def test_a_triangle_is_written_where_the_second_engine_read_triangles_on_that_line():
    """The same second witness as for a cross: Audiveris writes `inverted
    triangle` (on the held-out engraved pieces 79 and 459 of them)."""
    tree = _score(_tambourine_bar())
    other = _score(_tambourine_bar(("inverted triangle", "", "", "")))
    bars = [_TAMBOURINE]
    found = noteheads.as_printed(tree, _spans(1), {1: _reading(*_tokens(bars))},
                                 {1: _tambourine_page(bars)}, other)
    assert _heads(tree) == ["inverted triangle", "normal", "inverted triangle", "normal"]
    (doubt,) = found
    assert doubt["kind"] == noteheads.WRITTEN and "triangle" in doubt["detail"]


def test_a_triangle_nothing_else_confirms_is_a_doubt_that_names_it():
    """The drum-kit part's 557 tambourine heads, written round, with no
    triangle from the second engine: a doubt as before, but now it says what
    the page prints and offers it, instead of "neither ordinary nor a
    cross"."""
    tree = _score(_tambourine_bar())
    bars = [_TAMBOURINE]
    (doubt,) = noteheads.as_printed(tree, _spans(1), {1: _reading(*_tokens(bars))},
                                    {1: _tambourine_page(bars)}, _score(_tambourine_bar()))
    assert _heads(tree) == ["normal"] * 4
    assert doubt["kind"] == noteheads.UNSURE and "triangle" in doubt["detail"]
    assert "neither" not in doubt["detail"]
    assert doubt["suggestions"] == ["inverted triangle at B4@0, B4@1"]


# ------------------------------------------------------------ triangles point up, diamonds


def _up(page, x, y, hollow=False):
    """A triangle point up in the head's box; `hollow`: its outline only."""
    x1, y1, x2, y2 = _box(x, y)
    yy, xx = np.mgrid[0:page.shape[0], 0:page.shape[1]]
    t = (yy - y1) / (y2 - y1)
    inside = (t >= 0) & (t <= 1) & (abs(xx - x) <= t * (x2 - x1) / 2)
    if hollow:
        inside &= ~((t >= 0.3) & (t <= 0.82) & (abs(xx - x) <= t * (x2 - x1) / 2 - 4))
    page[inside] = 0


def _diamond(page, x, y, hollow=True):
    yy, xx = np.mgrid[0:page.shape[0], 0:page.shape[1]]
    away = abs(xx - x) / (W / 2) + abs(yy - y) / (H / 2)
    page[(away <= 1.0) & ((away >= 0.7) | (not hollow))] = 0


def test_a_triangle_point_up_is_white_beside_its_point_and_inked_at_its_base():
    """Measured on a drawn part's 57 triangles point up: beside the point no
    ink at all, the base's corners 0.60 to 0.82; a hollow diamond is 0.07
    beside the point with no base, a cross 0.23, ordinary heads 0.28 and
    more.  The triangle point down keeps its own rule in `shape`."""
    page = _page()
    _up(page, 100, 75)
    _up(page, 200, 87, hollow=True)
    _round(page, 300, 75)
    _cross(page, 400, 87)
    _diamond(page, 500, 75)
    _down(page, 560, 87)
    assert noteheads.triangle(page, _box(100, 75)) == (noteheads.TRIANGLE_UP, noteheads.FILLED)
    assert noteheads.shape(page, _box(100, 75), "eighth") == noteheads.TRIANGLE_UP
    assert noteheads.triangle(page, _box(200, 87)) == (noteheads.TRIANGLE_UP, noteheads.HOLLOW)
    for x, y in ((300, 75), (400, 87), (500, 75)):
        assert noteheads.triangle(page, _box(x, y)) is None, (x, y)
    assert noteheads.triangle(page, _box(560, 87)) == (noteheads.TRIANGLE, noteheads.FILLED)
    assert noteheads.shape(page, _box(560, 87), "eighth") == noteheads.TRIANGLE


def test_a_hollow_head_is_judged_only_for_a_diamond_or_a_triangle():
    page = _page()
    _up(page, 100, 87, hollow=True)
    _diamond(page, 200, 87)
    _round(page, 300, 87, hollow=True)
    assert noteheads.hollow_shape(page, _box(100, 87)) == noteheads.TRIANGLE_UP
    assert noteheads.hollow_shape(page, _box(200, 87)) == noteheads.DIAMOND
    assert noteheads.hollow_shape(page, _box(300, 87)) is None


# Triangle (the instrument) on the middle line, B4 (pos 4), twice a bar.
_UP_BAR = [(60, 4, "u"), (110, 5, "o"), (160, 4, "u"), (210, 5, "o")]


def _up_page(bars, hollow=False, draw=None):
    page = _page(width=120 + 260 * len(bars), height=200)
    for b, bar in enumerate(bars):
        for x, pos, what in bar:
            y = 150 - pos * GAP / 2
            if what == "o":
                _round(page, x + 260 * b, y)
            else:
                (draw or (lambda p, x, y: _up(p, x, y, hollow=hollow)))(page, x + 260 * b, y)
    return page


def test_triangles_point_up_the_page_shows_again_and_again_are_written_with_a_second_engine():
    """The second engine has no class for a triangle point up, so it cannot be
    the witness: the page's own repetition is, as for crosses with no second
    engine.  Two on a line stay a doubt that names and offers the shape."""
    bars = [_UP_BAR, _UP_BAR]
    tree = _score(_tambourine_bar(), _tambourine_bar())
    found = noteheads.as_printed(tree, _spans(2), {1: _reading(*_tokens(bars))},
                                 {1: _up_page(bars)}, _score(_tambourine_bar(), _tambourine_bar()))
    assert _heads(tree) == ["triangle", "normal", "triangle", "normal"] * 2
    assert all(d["kind"] == noteheads.WRITTEN for d in found)
    assert "point up" in found[0]["detail"]
    one = _score(_tambourine_bar())
    (doubt,) = noteheads.as_printed(one, _spans(1), {1: _reading(*_tokens(bars[:1]))},
                                    {1: _up_page(bars[:1])}, None)
    assert _heads(one) == ["normal"] * 4
    assert doubt["kind"] == noteheads.UNSURE and doubt["suggestions"] == ["triangle at B4@0, B4@1"]


def _half_bar(heads=("", "")):
    return "".join(_drum("B", 4, h or None, duration=8, value="half") for h in heads)


def _half_tokens(bars):
    return [[_token(x + 260 * b, pos, value="half") for x, pos, _what in bar]
            for b, bar in enumerate(bars)]


def test_hollow_triangles_and_diamonds_on_half_notes_are_read():
    """The drawn part's hollow triangles and diamonds were half notes, and a
    hollow head was never looked at.  A hollow diamond's witness is as a
    cross's: with a second engine that read none there, a doubt."""
    bars = [[(60, 4, "u"), (160, 4, "u")]] * 2
    tree = _score(_half_bar(), _half_bar())
    noteheads.as_printed(tree, _spans(2), {1: _reading(*_half_tokens(bars))},
                         {1: _up_page(bars, hollow=True)}, None)
    assert _heads(tree) == ["triangle"] * 4
    page = _up_page(bars, draw=_diamond)
    alone = _score(_half_bar(), _half_bar())
    noteheads.as_printed(alone, _spans(2), {1: _reading(*_half_tokens(bars))}, {1: page}, None)
    assert _heads(alone) == ["diamond"] * 4
    denied = _score(_half_bar(), _half_bar())
    found = noteheads.as_printed(denied, _spans(2), {1: _reading(*_half_tokens(bars))},
                                 {1: page}, _score(_half_bar(), _half_bar()))
    assert _heads(denied) == ["normal"] * 4
    assert {d["kind"] for d in found} == {noteheads.UNSURE}
    agreed = _score(_half_bar(), _half_bar())
    noteheads.as_printed(agreed, _spans(2), {1: _reading(*_half_tokens(bars))}, {1: page},
                         _score(_half_bar(("diamond", "")), _half_bar()))
    assert _heads(agreed) == ["diamond"] * 4


def test_a_lone_diamond_or_triangle_point_up_is_not_offered():
    """On 56 drawn pieces read as pictures, 7 offers of one diamond or one
    triangle point up on a line stood where the original prints none, and 1
    where it does: one alone on its line is not said."""
    bars = [[(60, 4, "u"), (110, 5, "o"), (160, 5, "o"), (210, 5, "o")]]
    tree = _score(_tambourine_bar())
    found = noteheads.as_printed(tree, _spans(1), {1: _reading(*_tokens(bars))},
                                 {1: _up_page(bars)}, None)
    assert _heads(tree) == ["normal"] * 4
    assert not any("triangle" in d["detail"] for d in found)


# ------------------------------------------------------------ the second look


def _slash(page, x, y):
    x1, y1, x2, y2 = _box(x, y)
    yy, xx = np.mgrid[0:page.shape[0], 0:page.shape[1]]
    inside = (xx >= x1) & (xx <= x2) & (yy >= y1) & (yy <= y2)
    page[inside & (abs((xx - x) / W + (yy - y) / H) * W < 4)] = 0


def _small_diamond(page, x, y, hollow=True):
    yy, xx = np.mgrid[0:page.shape[0], 0:page.shape[1]]
    away = abs(xx - x) / (W / 2) + abs(yy - y) / (H / 2)
    page[(away <= 1) & (away >= (.62 if hollow else 0))] = 0


def _in_a_ring(page, x, y):
    yy, xx = np.mgrid[0:page.shape[0], 0:page.shape[1]]
    out = np.hypot((xx - x) / (W / 2), (yy - y) / (H / 2))
    page[((out <= 1) & (out >= .9)) | (np.hypot((xx - x) / (W / 2), (yy - y) / (H / 2)) <= .72)] = 0


def _cross_over_a_head(page, x, y):
    _cross(page, x, y)
    _round(page, x, y + GAP / 2 - 4)


def _once_more(draw):
    page = _page()
    draw(page, 100, 87)
    assert noteheads.shape(page, _box(100, 87), "eighth") == noteheads.OTHER
    return noteheads.second_look(page, _box(100, 87), "eighth")


def test_a_head_of_no_known_shape_is_looked_at_again():
    """2,202 black heads of 25,560 on the 105 tuning pieces: 429 slashes, 365
    diamonds, 120 ordinary heads in a ring, 261 with a cross in one half."""
    assert _once_more(_slash) == (noteheads.SLASH, False)
    assert _once_more(_small_diamond) == (noteheads.DIAMOND, True)
    assert _once_more(lambda *at: _small_diamond(*at, hollow=False)) == (noteheads.DIAMOND, False)
    assert _once_more(_in_a_ring) == (noteheads.CIRCLED, False)
    assert _once_more(_cross_over_a_head) == (noteheads.HALF_CROSS, False)
    assert _once_more(_triangle) == (noteheads.OTHER, False)


def _written(draw, bars=2, clef="<clef><sign>percussion</sign></clef>"):
    page = _page(width=120 + 260 * bars, height=200)
    for b in range(bars):
        for x, pos, what in _BAR:
            (draw if what == "x" else _round)(page, x + 260 * b, 150 - pos * GAP / 2)
    tree = _score(*[_plain_bar()] * bars, clef=clef)
    return tree, noteheads.as_printed(tree, _spans(bars), {1: _reading(*_tokens([_BAR] * bars))}, {1: page},
                                      _score(*[_plain_bar()] * bars))


def test_slashes_diamonds_and_ringed_heads_shown_again_and_again_are_written():
    for draw, head in ((_slash, "slash"), (_small_diamond, "diamond"), (_in_a_ring, "circled")):
        tree, found = _written(draw)
        assert _heads(tree) == [head, "normal", head, "normal"] * 2
        assert [d["kind"] for d in found] == [noteheads.WRITTEN] * 2 and "again and again" in found[0]["detail"]
        assert {n.get("filled") for n in tree.iter("notehead")} == ({"no"} if head == "diamond" else {None})
        few, (doubt,) = _written(draw, bars=1)
        assert _heads(few) == ["normal"] * 4 and doubt["kind"] == noteheads.UNSURE


def test_on_a_pitched_staff_only_the_slash_is_written():
    treble = "<clef><sign>G</sign><line>2</line></clef>"
    assert _heads(_written(_slash, clef=treble)[0]) == ["slash", "normal", "slash", "normal"] * 2
    for draw in (_small_diamond, _in_a_ring):
        tree, found = _written(draw, clef=treble)
        assert _heads(tree) == ["normal"] * 8 and found == []


def test_half_a_cross_is_a_cross_only_on_a_line_of_crosses():
    """A cross a third over a round head has that head's ink in its lower
    half (100 on one part's hi-hat line); a blot among ordinary heads has
    it too, one in hundreds on its line."""
    tree, found = _written(_cross_over_a_head)
    assert _heads(tree) == ["x", "normal", "x", "normal"] * 2
    bars = 4
    page = _page(width=120 + 260 * bars, height=200)
    for b in range(bars):
        for k, (x, pos, _w) in enumerate(_BAR):
            (_cross_over_a_head if k == 0 and b < 3 else _round)(page, x + 260 * b, 150 - pos * GAP / 2)
    mixed = _score(*[_plain_bar()] * bars)
    found = noteheads.as_printed(mixed, _spans(bars), {1: _reading(*_tokens([_BAR] * bars))}, {1: page}, None)
    assert _heads(mixed) == ["normal"] * 16 and [d["kind"] for d in found] == [noteheads.UNSURE] * 3


def test_an_ordinary_head_written_by_hand_is_no_question():
    def by_hand(page, x, y):
        yy, xx = np.mgrid[0:page.shape[0], 0:page.shape[1]]
        dx, dy = xx - x, yy - y
        c, s = np.cos(.5), np.sin(.5)
        page[((dx * c - dy * s) / (W / 2)) ** 2 + ((dx * s + dy * c) / (H / 2.8)) ** 2 <= 1] = 0

    assert _once_more(by_hand) == (noteheads.ROUND, False)
    tree, found = _written(by_hand)
    assert _heads(tree) == ["normal"] * 8 and found == []
