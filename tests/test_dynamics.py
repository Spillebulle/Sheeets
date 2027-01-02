"""Dynamics put on the note they are printed at (`dynamics`), and the counter
that holds them against a key (`tools/dynamics.py`).

Pages are built as in `test_drawn.py`: a reading with bars and heads at known
places, dynamics as the first engine boxes them, the file it would write, and
for a drawn page the characters of a music font.  No PDF and no score.  The
figures in the docstrings are from `NOTES.md`, "Dynamics (2026-12-02)".
"""

import importlib.util
from fractions import Fraction
from pathlib import Path
from xml.etree import ElementTree as ET

from sheeets import dynamics, places, vector
from sheeets.transcribe import PageRead

TOP, SPACE = 100.0, 14.0
BAR, LEFT, STEP = 400.0, 200.0, 85.0
FONT = "MusicText"
WIDTH = {"p": 16.0, "f": 16.0, "m": 24.0, "s": 12.0, "z": 12.0}

NOTE = ("<note><unpitched><display-step>C</display-step><display-octave>5</display-octave>"
        "</unpitched><duration>4</duration><voice>1</voice><type>quarter</type></note>")


def _dyn(name):
    return (f'<direction placement="below"><direction-type><dynamics><{name} /></dynamics>'
            "</direction-type></direction>")


def _wedge(kind):
    return f'<direction><direction-type><wedge type="{kind}" /></direction-type></direction>'


def _bar(*at, notes=4):
    """A bar of quarters; `at` is (note the thing stands before, the thing)."""
    out = ""
    for n in range(notes + 1):
        out += "".join(thing for k, thing in at if k == n)
        out += NOTE if n < notes else ""
    return out


def _score(*bars):
    body = "".join(f'<measure number="{n}">{bar}</measure>' for n, bar in enumerate(bars, 1))
    return ET.ElementTree(ET.fromstring(
        '<score-partwise><part-list><score-part id="P1"/></part-list><part id="P1">'
        + body + "</part></score-partwise>"))


def _head(bar, n):
    """The middle of a head: its left edge is 8 px left of it."""
    return LEFT + bar * BAR + 50 + n * STEP


def _token(kind, box):
    return {"cls": {"v": kind, "det": kind}, "real": {"p": 1.0, "det": 1.0},
            "grace": {"v": "none"}, "box": list(box)}


def _ink(name, bar, n, left=-8.0, right=0.0):
    """The box of a dynamic whose left edge stands `left` from the left edge
    of head `n`."""
    x = _head(bar, n) - 8 + left
    return [x, TOP + 90, x + sum(WIDTH[c] for c in name) + right, TOP + 112]


def _reading(bars, seen=()):
    """`seen` is (name, bar, box) of each dynamic the reader kept."""
    tokens = []
    for bar in range(bars):
        x0 = LEFT + bar * BAR
        tokens.append({"cls": {"v": "measure", "det": "measure"}, "real": {"p": 1.0},
                       "clef": {"v": "perc" if not bar else None},
                       "box": [x0, TOP, x0 + BAR, TOP + 4 * SPACE]})
        tokens += [_token("note_quarter", [_head(bar, n) - 8, TOP + 21, _head(bar, n) + 8, TOP + 35])
                   for n in range(4)]
        tokens += [_token(f"dynam_{name}", box) for name, at, box in seen if at == bar]
        tokens.append(_token("barLine_single", [x0 + BAR - 2, TOP, x0 + BAR + 2, TOP + 56]))
    return {"tokens": {str(i): t for i, t in enumerate(tokens)}, "staves": 1, "systems": 1}


def _characters(name, box, font=FONT, code=ord):
    out, x = [], box[0]
    for letter in name:
        out.append(vector.Glyph(font, code(letter), x, box[3] - 6, 29.0, x + WIDTH.get(letter, 14)))
        x += WIDTH.get(letter, 14)
    return out


def _spans(bars):
    return [PageRead(page=1, first_measure=0, measures=bars, parts=1)]


def _run(tree, bars, read, drawn=None, seen=None):
    """`read` as `_reading` takes it; `drawn` the characters of the page."""
    layers = {1: vector.Layer(glyphs=list(drawn), scale=4.0)} if drawn is not None else {}
    boxes = {1: [(f"dynam_{name}", box) for name, _bar_, box in (read if seen is None else seen)]}
    return dynamics.as_printed(tree, _spans(bars), {1: _reading(bars, read)}, layers, boxes)


def _held(tree):
    """(bar, notes before it, name) of each dynamic, and of each hairpin end."""
    out = []
    for index, measure in enumerate(tree.getroot().find("part").findall("measure")):
        before = 0
        for child in measure:
            before += child.tag == "note"
            out += [(index, before, mark.tag) for group in child.iter("dynamics") for mark in group]
            out += [(index, before, w.get("type")) for w in child.iter("wedge")]
    return out


# Twelve dynamics, all with their left edge 8 px left of their head's: enough to
# see how the page lines them up.
USUAL = [("mf" if bar % 2 else "p", bar, 0) for bar in range(12)]


def _page(*more, usual=USUAL):
    """(what the reader kept, the file it writes of it) for the usual twelve and
    `more` as (name, bar, the note it is printed at, the note the file has it at)."""
    read = [(name, bar, _ink(name, bar, n)) for name, bar, n in usual]
    at = {bar: [(n, _dyn(name))] for name, bar, n in usual}
    for name, bar, n, written in more:
        read.append((name, bar, _ink(name, bar, n)))
        at.setdefault(bar, []).append((written, _dyn(name)))
    bars = max(bar for _name, bar, _box in read) + 1
    return read, [_bar(*at.get(bar, [])) for bar in range(bars)], bars


# ------------------------------------------------------------ on a scan


def test_a_dynamic_under_the_last_note_of_a_bar_is_written_at_that_note():
    """A real part prints the mf a crescendo leads to under the last rest of
    a bar.  The first engine wrote it after that rest, and a player saw it
    in the next bar.  Eighteen of the part's 132 dynamics stood one note late
    so, or after the last one."""
    read, bars, count = _page(("mf", 12, 3, 4))
    tree = _score(*bars)
    found = _run(tree, count, read)
    assert (12, 3, "mf") in _held(tree) and (12, 4, "mf") not in _held(tree)
    assert found[0]["resolved"] == dynamics.PLACED
    assert "mf in bar 13 to note or rest 4 (was after the last note)" in found[0]["detail"]


def test_a_dynamic_written_one_note_late_goes_back_and_the_others_stay():
    read, bars, count = _page(("mf", 12, 1, 2))
    tree = _score(*bars)
    before = _held(_score(*bars))
    _run(tree, count, read)
    assert [h for h in _held(tree) if h[0] != 12] == [h for h in before if h[0] != 12]
    assert [h for h in _held(tree) if h[0] == 12] == [(12, 1, "mf")]


def test_a_file_whose_dynamics_stand_where_they_are_printed_is_not_touched():
    read, bars, count = _page()
    tree = _score(*bars)
    before = ET.tostring(tree.getroot())
    assert _run(tree, count, read) == []
    assert ET.tostring(tree.getroot()) == before


def test_the_page_says_whether_it_lines_dynamics_up_by_their_left_or_their_middle():
    """One program sets the left edge of every dynamic 0.6 of a staff space
    left of its note's, whatever its width; another sets the middles over
    each other.  A wide dynamic between two close notes is the nearer one's
    only once that is known."""
    from sheeets import places
    tree = _score(*[_bar()] * 12)
    bars = {b.index: b for b in places.on_page(tree, _spans(12)[0], _reading(12))}
    names = ["p", "mf", "pp", "sfz", "ppp", "f", "mp", "ff", "mf", "ppp", "p", "mf"]
    left = [(dynamics.Word(name, *_ink(name, k, 1)[::2], 200.0), bars[k])
            for k, name in enumerate(names)]
    which, shift = dynamics.alignment(left)
    assert which == "left" and abs(shift + 8 / SPACE) < 0.11
    middle = []
    for k, name in enumerate(names):
        half = sum(WIDTH[c] for c in name) / 2
        middle.append((dynamics.Word(name, _head(k, 1) - half, _head(k, 1) + half, 200.0), bars[k]))
    which, shift = dynamics.alignment(middle)
    assert which == "middle" and abs(shift) < 0.11
    assert dynamics.alignment(left[:4]) == ("middle", 0.0)      # too few to say


def test_a_dynamic_halfway_between_two_notes_is_left_where_it_was():
    read, bars, count = _page()
    read.append(("f", 12, _ink("f", 12, 1, left=-8 + STEP / 2)))
    bars.append(_bar((2, _dyn("f"))))
    tree = _score(*bars)
    assert _run(tree, count + 1, read) == []


def test_two_dynamics_over_one_long_note_are_not_put_on_top_of_each_other():
    """"f" and then "p" under one held note: both are nearest that note, and
    only one of them begins with it."""
    read, bars, count = _page()
    read += [("f", 12, _ink("f", 12, 3)), ("p", 12, _ink("p", 12, 3, left=12.0))]
    bars.append(_bar((3, _dyn("f")), (4, _dyn("p"))))
    tree = _score(*bars)
    assert _run(tree, count + 1, read) == []


def test_a_hairpin_that_led_to_a_dynamic_still_stops_before_it():
    read, bars, count = _page()
    read.append(("mf", 12, _ink("mf", 12, 3)))
    bars.append(_bar((1, _wedge("crescendo")), (4, _wedge("stop")), (4, _dyn("mf"))))
    tree = _score(*bars)
    _run(tree, count + 1, read)
    assert [h for h in _held(tree) if h[0] == 12] == [
        (12, 1, "crescendo"), (12, 3, "stop"), (12, 3, "mf")]


def test_on_a_scan_nothing_is_put_in_or_taken_out():
    """The detector's boxes are where the file's dynamics came from, so a
    box with none in the file and one in the file with no box are one
    reader's two opinions."""
    read, bars, count = _page()
    read.append(("sfz", 12, _ink("sfz", 12, 2)))
    bars += [_bar(), _bar((0, _dyn("p")))]
    tree = _score(*bars)
    assert _run(tree, count + 2, read) == []
    assert (13, 0, "p") in _held(tree) and not [h for h in _held(tree) if h[2] == "sfz"]


def _rest_with(box, confidence):
    """A rest of two bars with `p` in it, read at `box`."""
    rest = '<note><rest measure="yes"/><duration>16</duration></note>'
    tree = _score("<attributes><measure-style><multiple-rest>2</multiple-rest></measure-style></attributes>"
                  + _dyn("p") + rest, rest, _bar())
    tokens = [{"cls": {"v": "measure", "det": "measure"}, "real": {"p": 1.0}, "clef": {"v": "perc"},
               "box": [LEFT, TOP, LEFT + BAR, TOP + 4 * SPACE]},
              _token("multiRest", [LEFT + 100, TOP + 21, LEFT + 300, TOP + 35]),
              {**_token("dynam_p", box), "real": {"p": 1.0, "det": confidence},
               "cls": {"v": "dynam_p", "det": "dynam_p", "p": confidence}},
              _token("barLine_single", [LEFT + BAR - 2, TOP, LEFT + BAR + 2, TOP + 56])]
    second = _reading(1)["tokens"].values()
    for token in second:
        token["box"] = [token["box"][0] + BAR, token["box"][1], token["box"][2] + BAR, token["box"][3]]
        token.pop("clef", None)
    read = {"tokens": {str(i): t for i, t in enumerate([*tokens, *second])}, "staves": 1, "systems": 1}
    out = dynamics.as_printed(tree, [PageRead(page=1, first_measure=0, measures=3, parts=1)], {1: read}, {}, {})
    return [d["resolved"] for d in out], len(list(tree.iter("dynamics")))


def test_the_number_over_a_multi_bar_rest_is_no_dynamic():
    over = [LEFT + 190, TOP - 35, LEFT + 210, TOP - 12]
    assert _rest_with(over, 0.31) == ([dynamics.COUNTED], 0)
    assert _rest_with(over, 0.9) == ([], 1)                                    # surely one
    assert _rest_with([LEFT + 190, TOP + 80, LEFT + 210, TOP + 102], 0.31) == ([], 1)     # under the staff
    assert _rest_with([LEFT + 20, TOP - 35, LEFT + 40, TOP - 12], 0.31) == ([], 1)        # at the bar's head


def test_a_dynamic_is_never_moved_to_a_later_note():
    """The first engine's rule only ever writes one late.  In a part written
    by hand, the one move to a later note was wrong."""
    read, bars, count = _page(("mf", 12, 2, 1))
    tree = _score(*bars)
    assert _run(tree, count, read) == []
    assert (12, 1, "mf") in _held(tree)


def test_where_the_page_does_not_say_how_it_aligns_a_dynamic_a_space_off_stays():
    """A photocopied part with few dynamics prints them a space left of their
    notes, and an sf was moved off its note to the rest before."""
    for off, moves in ((SPACE, False), (0.3 * SPACE, True)):
        box = _ink("f", 0, 1, left=off)
        tree = _score(_bar((2, _dyn("f"))))
        _run(tree, 1, [("f", 0, box)])
        assert ((0, 1, "f") in _held(tree)) is moves


def test_a_dynamic_with_an_offset_stands_where_the_offset_puts_it():
    """A bar taken from the second engine holds its directions before the
    first note with the distance to theirs."""
    read, bars, count = _page()
    read.append(("mf", 12, _ink("mf", 12, 2)))
    late = _dyn("mf").replace("</direction>", "<offset>{}</offset></direction>")
    for ticks, moves in ((8, False), (12, True)):
        tree = _score(*bars, _bar((0, late.format(ticks))))
        assert bool(_run(tree, count + 1, read)) is moves
        assert ((12, 2, "mf") in _held(tree)) is moves       # moved: no offset left on it
        assert bool(list(tree.iter("offset"))) is not moves


# ------------------------------------------------------------ the line below


DROP = 150.0        # from one line of the page to the next


def _two_lines(box, bars=12):
    """The reading of two lines of `bars` bars, with the usual dynamics under
    the upper one and an sfz at `box` the reader gave the lower one's bar."""
    read = [(name, bar, _ink(name, bar, n)) for name, bar, n in USUAL]
    tokens = list(_reading(bars, read)["tokens"].values())
    lower = [dict(t, box=[t["box"][0], t["box"][1] + DROP, t["box"][2], t["box"][3] + DROP])
             for t in _reading(bars)["tokens"].values()]
    at = [k for k, t in enumerate(lower) if t["cls"]["v"] == "measure"][3]
    lower.insert(at + 1, _token("dynam_sfz", box))
    every = [*tokens, *lower]
    return {"tokens": {str(i): t for i, t in enumerate(every)}, "staves": 2, "systems": 2}


def _run_lines(box, *below):
    """The dynamics of bars 3 (upper line) and 15 (lower line) afterwards."""
    tree = _score(*[_bar((0, _dyn(name))) for name, _bar_, _n in USUAL],
                  *[_bar(*(below if k == 3 else ())) for k in range(12)])
    found = dynamics.as_printed(tree, _spans(24), {1: _two_lines(box)}, {}, {})
    return [h for h in _held(tree) if h[2] == "sfz"], found


def test_a_dynamic_read_over_the_next_line_goes_back_under_its_own():
    """On a photocopied march with its lines close together eight dynamics
    stood five to seven bars late, over bars that print none, and a ninth was
    in no bar at all: the bar below had been taken from the second engine."""
    box = _ink("sfz", 3, 2)
    held, found = _run_lines(box, (2, _dyn("sfz")))
    assert held == [(3, 2, "sfz")]
    assert "sfz from over bar 16 to under bar 4" in found[0]["detail"]
    held, found = _run_lines(box)
    assert held == [(3, 2, "sfz")]
    assert "sfz put in under bar 4" in found[0]["detail"]


def test_a_dynamic_over_the_next_line_and_in_line_with_no_note_above_it_stays():
    """A smudge between two lines was read as an f.  In line with no note of
    the line over it, nothing says it is that line's."""
    held, found = _run_lines(_ink("sfz", 3, 2, left=-8 + STEP / 2 - 6), (2, _dyn("sfz")))
    assert held == [(15, 2, "sfz")] and found == []


def test_near_a_note_of_a_run_is_no_nearer_than_near_one_that_stands_alone():
    """An `f` hung 0.65 of a space beside the last note of its bar, and 0.32
    beside one of sixteen sixteenths on the line below, where nothing is ever
    further than 0.9 from a note.  It was left on the line below, silently."""
    bar = places.Bar(0, 0, 0.0, 300.0, 100.0, 180.0)
    alone = dynamics._by_chance((1, -0.65, [7.8, -0.65]), bar)
    run = dynamics._by_chance((2, 0.32, [3.92, 2.12, 0.32, -1.48]), bar)
    assert alone < 0.1 < run
    assert dynamics._by_chance((0, 3.0, [3.0]), bar) == 0.2      # one note: the bar's width


# ------------------------------------------------------------ on a drawn page


def _drawn(read, code=ord):
    return [g for name, _bar_, box in read for g in _characters(name, box, code=code)]


def test_the_letters_of_dynamics_are_learned_from_the_detectors_boxes_not_a_table():
    """A browser that printed a part to PDF again had moved most of its music
    characters into private codes."""
    read, _bars, _count = _page(("sfz", 12, 1, 1))
    moved = {c: 0xE100 + k for k, c in enumerate("mpfsz")}
    layer = vector.Layer(glyphs=_drawn(read, code=moved.get))
    named = dynamics.letters({1: layer}, {1: [(f"dynam_{n}", b) for n, _at, b in read]})
    assert named == {(FONT, code): letter for letter, code in moved.items()}


def test_the_p_of_a_word_is_not_a_dynamic_however_often_the_detector_says_so():
    """Three times on an engraved page, and twice on a real part, a P or p of
    an instrument's name was read as a dynamic p and written."""
    read, _bars, _count = _page()
    word = []
    for k in range(3):      # "pppp" in a text font: each p stands where nothing was boxed too
        word += _characters("pppp", [200.0 + 300 * k, 20.0, 0, 46.0], font="Text")
    boxes = [("dynam_p", [200.0 + 300 * k, 20.0, 216.0 + 300 * k, 46.0]) for k in range(3)]
    named = dynamics.letters({1: vector.Layer(glyphs=_drawn(read) + word)},
                             {1: [(f"dynam_{n}", b) for n, _at, b in read] + boxes})
    assert {font for font, _code in named} == {FONT}


def test_a_dynamic_the_page_does_not_draw_is_taken_out_and_one_it_draws_is_put_in():
    read, bars, count = _page()
    missed = ("sfz", 12, _ink("sfz", 12, 2))
    ghost = [200.0 + 13 * BAR, 40.0, 216.0 + 13 * BAR, 60.0]
    bars += [_bar(), _bar((0, _dyn("p")))]
    tree = _score(*bars)
    found = _run(tree, count + 2, [*read, ("p", 13, ghost)], drawn=_drawn([*read, missed]))
    held = _held(tree)
    assert (12, 2, "sfz") in held and not [h for h in held if h[0] == 13]
    assert [f["resolved"] for f in found] == [dynamics.DRAWN]
    assert "put in: sfz in bar 13 at note or rest 3" in found[0]["detail"]
    assert "does not draw there: p in bar 14" in found[0]["detail"]


def test_a_dynamic_drawn_with_a_character_seen_once_is_not_taken_out():
    """One character for a whole sfz, in a font of its own: one vote gives it
    no name, and "not known" was taken for "not drawn" (2027-01-01)."""
    read, bars, count = _page()
    box = _ink("sfz", 12, 0)
    bars.append(_bar((0, _dyn("sfz"))))
    alone = [vector.Glyph("Petrucci", 0xDF, box[0], box[3] - 6, 29.0, box[2])]
    tree = _score(*bars)
    _run(tree, count + 1, [*read, ("sfz", 12, box)], drawn=_drawn(read) + alone)
    assert (12, 0, "sfz") in _held(tree)
    # A digit is drawn in many places nothing was boxed as a dynamic: that is known enough.
    more = [vector.Glyph("Petrucci", 0xDF, 200.0 + 90 * k, 20.0, 29.0, 216.0 + 90 * k) for k in range(3)]
    tree = _score(*bars)
    _run(tree, count + 1, [*read, ("sfz", 12, box)], drawn=_drawn(read) + alone + more)
    assert (12, 0, "sfz") not in _held(tree)


OLDER = {"p": 0x70, "f": 0x66, "mf": 0x46, "ff": 0x192, "fff": 0xCF}     # the older fonts' characters


def _older(name, box, font="Jazz"):
    """One character for the whole dynamic, its pen 4 px left of its ink."""
    return [vector.Glyph(font, OLDER[name], box[0] - 4, box[3] - 6, 72.0, box[2])]


def test_a_font_of_the_older_layout_names_a_dynamic_boxed_once_or_as_another():
    """Each f and fff of a jazz part was taken out: the fff had been boxed once
    as an ff, the f was boxed at two of its six places, with its pen left of
    the box at the rest, and the font's noteheads, which have the code of the
    letter oe, passed for words of text (2027-01-02)."""
    read, bars, count = _page()
    more = [("f", 12, _ink("f", 12, 0)), ("fff", 13, _ink("fff", 13, 0)), ("fff", 14, _ink("fff", 14, 0))]
    drawn = [g for name, _at, box in [*read, *more] for g in _older(name, box)]
    drawn += [vector.Glyph("Jazz", 0x153, 200.0 + 20 * k, 20.0, 72.0, 220.0 + 20 * k) for k in range(9)]
    drawn += _older("f", [700.0, 20.0, 716.0, 46.0]) + _older("f", [900.0, 20.0, 916.0, 46.0])
    bars += [_bar((0, _dyn(name))) for name, _at, _box in more]
    tree = _score(*bars)
    _run(tree, count + 3, [*read, *more], drawn=drawn,
         seen=[*read, *more[:2], ("ff", 14, more[2][2])])
    held = _held(tree)
    assert [h for h in held if h[0] >= 12] == [(12, 0, "f"), (13, 0, "fff"), (14, 0, "fff")]


def test_a_printed_two_is_no_p_whatever_the_detector_says():
    """64 twos of time signatures and repeat signs in 49 drawn pieces were
    boxed as a p, all those of two pieces among them."""
    read, _bars, _count = _page()
    for font, code in (("Opus", 0x32), ("FinaleMaestro", 0xE082), ("Opus", 0xF032)):
        spots = [[200.0 + 300 * k, 20.0, 216.0 + 300 * k, 46.0] for k in range(4)]
        twos = [vector.Glyph(font, code, b[0], b[3] - 6, 29.0, b[2]) for b in spots]
        layer = vector.Layer(glyphs=_drawn(read) + twos)
        seen = {1: [(f"dynam_{n}", b) for n, _at, b in read] + [("dynam_p", b) for b in spots]}
        named = dynamics.letters({1: layer}, seen)
        assert (font, code) not in named and not dynamics.unnamed({1: layer}, seen, named)


def test_a_dynamic_read_as_another_is_what_the_page_draws():
    read, bars, count = _page()
    bars.append(_bar((0, _dyn("f"))))
    printed = ("p", 12, _ink("p", 12, 0))
    tree = _score(*bars)
    found = _run(tree, count + 1, [*read, ("f", 12, printed[2])], drawn=_drawn([*read, printed]))
    assert (12, 0, "p") in _held(tree) and (12, 0, "f") not in _held(tree)
    assert "p in bar 13 (was f)" in found[0]["detail"]


def test_a_dynamic_in_the_middle_of_a_sentence_is_not_one_to_play():
    """A boxed instruction over the staff that names an mp among its words
    was an mp at the end of its bar."""
    read, bars, count = _page()
    box = _ink("mp", 12, 2)
    bars.append(_bar((2, _dyn("mp"))))
    words = _characters("than", [box[0] - 62, 0, 0, box[3]], font="Text") \
        + _characters("not", [box[2] + 6, 0, 0, box[3]], font="Text")
    for word, stays in ((words, False), (words[4:], True)):     # "mp dolce" is one to play
        tree = _score(*bars)
        _run(tree, count + 1, [*read, ("mp", 12, box)],
             drawn=_drawn([*read, ("mp", 12, box)]) + word)
        assert ((12, 2, "mp") in _held(tree)) is stays


def test_touching_letters_are_one_dynamic_and_two_dynamics_side_by_side_are_two():
    named = {(FONT, ord(c)): c for c in "pmfsz"}
    for drawn, names in ((["sfz"], ["sfz"]), (["ppsfz"], ["pp", "sfz"]), (["f", "p"], ["f", "p"])):
        glyphs, x = [], 100.0
        for name in drawn:
            glyphs += _characters(name, [x, 0, 0, 200.0])
            x = glyphs[-1].right + 4
        words, said = dynamics.drawn_words(vector.Layer(glyphs=glyphs), named)
        assert [w.name for w in words] == names and not said


def test_an_m_set_apart_from_its_p_is_still_an_mp():
    """One program leaves a tenth of the font's height between the m and the
    p, as much as another leaves between two dynamics.  But an m alone is
    none.  Splitting at the gap made 10 mp of 44 engraved pieces into p."""
    named = {(FONT, ord(c)): c for c in "pmfsz"}
    m = _characters("m", [100.0, 0, 0, 200.0])
    glyphs = m + _characters("p", [m[-1].right + 4, 0, 0, 200.0])
    words, _said = dynamics.drawn_words(vector.Layer(glyphs=glyphs), named)
    assert [w.name for w in words] == ["mp"]


def test_a_drawing_the_detector_does_not_agree_with_is_only_used_as_a_scan_is():
    """Four in five of the detector's dynamics must be what the drawing has
    there before one is taken out or put in on its word."""
    read, bars, count = _page()
    wrong = [("ff" if k > 5 else name, bar, box) for k, (name, bar, box) in enumerate(read)]
    bars.append(_bar((0, _dyn("p"))))
    tree = _score(*bars)
    before = _held(tree)
    glyphs = _drawn(read)
    _run(tree, count + 1, read, drawn=glyphs, seen=wrong)
    assert _held(tree) == before


def test_a_drawn_dynamic_over_no_known_bar_keeps_the_files_and_is_said_where_it_has_none():
    read, bars, count = _page()
    off = _ink("sfz", 14, 0)                       # right of every bar the reading has
    for kept in (True, False):
        tree = _score(*bars[:-1], _bar((0, _dyn("mf")), *([(3, _dyn("sfz"))] if kept else [])))
        found = _run(tree, count, read, drawn=_drawn([*read, ("sfz", 12, off)]))
        assert bool([h for h in _held(tree) if h[2] == "sfz"]) is kept
        assert [f for f in found if not f["resolved"]] == [] if kept else \
            "sfz" in [f for f in found if not f["resolved"]][0]["detail"]


# ------------------------------------------------------------ the counter

def _tool():
    path = Path(__file__).resolve().parents[1] / "tools" / "dynamics.py"
    spec = importlib.util.spec_from_file_location("tools_dynamics", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_counter_gives_a_dynamic_the_beat_of_the_note_it_stands_at():
    tool = _tool()
    tree = _score("<attributes><divisions>4</divisions></attributes>"
                  + _bar((1, _dyn("p")), (4, _dyn("mf"))))
    assert tool.dynamics(tree.getroot().find("part")) == [[(Fraction(1), "p"), (Fraction(4), "mf")]]


def test_the_counter_tells_a_wrong_beat_from_a_wrong_mark_bar_or_none():
    tool = _tool()
    one, two = Fraction(1), Fraction(2)
    sorts = lambda key, read: sorted(s for s, _at, _what in tool.judge(key, read))  # noqa: E731
    assert sorts([[(one, "p")]], [[(one, "p")]]) == ["right"]
    assert sorts([[(one, "p")]], [[(two, "p")]]) == ["beat"]
    assert sorts([[(one, "p")]], [[(one, "f")]]) == ["mark"]
    assert sorts([[(one, "p")], []], [[], [(one, "p")]]) == ["bar"]
    assert sorts([[(one, "p")]], [[(two, "f")]]) == ["invented", "missing"]
