"""The small signs of a drawn page on the notes they are drawn at (`drawn_signs`).

The page is drawn by `drawn_page.Page`; the file is the one the first engine
would have written.  No PDF and no score.  What each case was on real paper is
in `NOTES.md`, "Small signs from the page's own drawing".
"""

from xml.etree import ElementTree as ET

from drawn_page import LEFT, MUSIC, SPACE, TOP, WIDE, Page
from test_drawn_bars import FOUR, measures, note, rest, score

from sheeets import drawn_signs, staff_text, texts, vector
from sheeets.transcribe import PageRead

ACCENT, DOT, FLAG, WAVE = 62, 46, 106, 8719


def head_x(bar, n, of=4):
    """Where `Page.line` draws head `n` of a bar of `of`: its left edge."""
    return LEFT + WIDE * bar + 80 + n * 200 / of


def sign(page, code, name, x, y, boxed=True, size=56.0):
    page.glyph(MUSIC, code, x, y, size)
    if boxed:
        page.boxes.append((name, [x, y - 6, x + 16, y + 6]))


def accent(page, x, y, boxed=True):
    sign(page, ACCENT, "artic_acc", x, y, boxed)


def write(page, tree, items=()):
    bars = len(measures(tree))
    return drawn_signs.as_printed(tree, [PageRead(page=1, first_measure=0, measures=bars, parts=1)],
                                  {1: page.reading()}, {1: page.layer}, {1: page.boxes}, items)


def with_signs(*tags, of=None):
    """A note of a file with articulations."""
    return (of or note()).replace("</note>", "<notations><articulations>" + "".join(
        f"<{tag}/>" for tag in tags) + "</articulations></notations></note>")


def held(measure):
    return [[a.tag for a in n.findall("notations/articulations/*")] for n in measure.findall("note")]


def four_lines(page, last=4):
    """Three bars a line, proved by their numbers; the middles of the lines."""
    return [page.line(0, [4, 4, last], first=(4, 4)), page.line(1, [4, 4], number=4),
            page.line(2, [4], number=6)]


# ------------------------------------------------------------ articulation

def test_an_accent_drawn_over_a_note_is_written_on_it():
    """Two bars of a real part had eight dots drawn and none in the file."""
    page = Page()
    y = four_lines(page)[0]
    for n in range(4):
        accent(page, head_x(0, n), y - 4 * SPACE, boxed=n < 3)
    marked = with_signs("accent")
    tree = score([marked * 3 + note(), FOUR, FOUR], [FOUR, FOUR], [FOUR])
    found = write(page, tree)
    assert held(measures(tree)[0]) == [["accent"]] * 4
    assert [d["resolved"] for d in found] == [drawn_signs.ARTICULATED]
    assert "accent on note 4 of bar 1" in found[0]["detail"]


def test_an_accent_on_the_grace_note_goes_to_the_note_after_it():
    page = Page()
    y = page.line(0, [["~eighth", "quarter", "quarter", "quarter", "quarter"], 4, 4], first=(4, 4))
    page.line(1, [4, 4], number=4)
    page.line(2, [4], number=6)
    accent(page, head_x(0, 1, 5), y - 4 * SPACE)
    for n in range(3):
        accent(page, head_x(1, n), y - 4 * SPACE)
    tree = score([with_signs("accent", of=note("eighth", grace=True)) + FOUR,
                  with_signs("accent") * 3 + note(), FOUR], [FOUR, FOUR], [FOUR])
    write(page, tree)
    assert held(measures(tree)[0]) == [[], ["accent"], [], [], []]


def test_an_accent_over_a_head_no_reading_holds_is_taken_off_its_neighbour():
    """Its own note is an open doubt of `drawn_bars`; the grace note before it
    never had the accent."""
    page = Page()
    y = page.line(0, [["~eighth", "?quarter", "quarter", "quarter", "quarter"], 4, 4], first=(4, 4))
    page.line(1, [4, 4], number=4)
    page.line(2, [4], number=6)
    accent(page, head_x(0, 1, 5), y - 4 * SPACE)
    for n in range(3):
        accent(page, head_x(1, n), y - 4 * SPACE)
    gap = "<forward><duration>4</duration></forward>"
    tree = score([with_signs("accent", of=note("eighth", grace=True)) + gap + note() * 3,
                  with_signs("accent") * 3 + note(), FOUR], [FOUR, FOUR], [FOUR])
    found = write(page, tree)
    assert held(measures(tree)[0]) == [[], [], [], []]
    assert "the reading has no note for" in found[0]["detail"]


def test_a_sign_with_no_name_by_a_note_keeps_what_the_file_has_there():
    """A character seen too seldom to be named may be that very accent."""
    page = Page()
    y = four_lines(page)[0]
    for n in range(3):
        accent(page, head_x(0, n), y - 4 * SPACE)
    page.glyph(MUSIC, 99, head_x(0, 3), y + 4 * SPACE)
    tree = score([with_signs("accent") * 4, FOUR, FOUR], [FOUR, FOUR], [FOUR])
    assert write(page, tree) == []
    assert held(measures(tree)[0]) == [["accent"]] * 4


def test_a_dot_beside_a_head_is_no_staccato():
    page = Page()
    y = four_lines(page)[0]
    for n in range(3):
        sign(page, DOT, "artic_stacc", head_x(0, n), y + 2 * SPACE)
    sign(page, DOT, "artic_stacc", head_x(0, 3) + 22, y - 7, boxed=False)
    tree = score([with_signs("staccato") * 3 + note(), FOUR, FOUR], [FOUR, FOUR], [FOUR])
    assert write(page, tree) == []


def test_a_bar_whose_notes_are_not_the_heads_drawn_is_left_alone():
    page = Page()
    y = four_lines(page)[0]
    for n in range(4):
        accent(page, head_x(0, n), y - 4 * SPACE)
    tree = score([note() + rest(3), FOUR, FOUR], [FOUR, FOUR], [FOUR])
    assert write(page, tree) == []


# ------------------------------------------------------------ ties

def curve(page, x0, x1, y):
    page.layer.curves.append(vector.Curve(x0, y, x1, y, y - 8))


def tied(measure):
    return [[t.get("type") for t in n.findall("notations/tied")] for n in measure.findall("note")]


def test_a_curve_between_two_heads_level_with_each_other_is_a_tie():
    page = Page()
    y = four_lines(page)[0]
    curve(page, head_x(0, 3) + 14, head_x(1, 0) + 2, y - 8)
    tree = score([FOUR, FOUR, FOUR], [FOUR, FOUR], [FOUR])
    found = write(page, tree)
    assert tied(measures(tree)[0])[3] == ["start"] and tied(measures(tree)[1])[0] == ["stop"]
    assert [t.get("type") for t in measures(tree)[0].findall("note")[3].findall("tie")] == ["start"]
    assert "bar 1 to 2" in found[0]["detail"]


def test_a_tie_broken_over_a_line_end_is_two_curves():
    """One of a real part's eight ties, and the one the file lacked."""
    page = Page()
    lines = four_lines(page)
    curve(page, head_x(2, 3) + 14, LEFT + 3 * WIDE - 4, lines[0] - 8)
    curve(page, head_x(0, 0) - 30, head_x(0, 0) + 2, lines[1] - 8)
    tree = score([FOUR, FOUR, FOUR], [FOUR, FOUR], [FOUR])
    write(page, tree)
    assert tied(measures(tree)[2])[3] == ["start"] and tied(measures(tree)[3])[0] == ["stop"]


def test_a_curve_from_a_grace_note_is_no_tie():
    page = Page()
    y = page.line(0, [["~eighth", "quarter", "quarter", "quarter", "quarter"], 4, 4], first=(4, 4))
    page.line(1, [4, 4], number=4)
    page.line(2, [4], number=6)
    curve(page, head_x(0, 0, 5) + 14, head_x(0, 1, 5) + 2, y - 8)
    tree = score([note("eighth", grace=True) + FOUR, FOUR, FOUR], [FOUR, FOUR], [FOUR])
    assert write(page, tree) == []


def test_a_bow_over_a_rest_is_no_tie():
    """Two notes of one pitch with a rest between, slurred on an engraved page."""
    page = Page()
    y = four_lines(page)[0]
    curve(page, head_x(0, 3) + 14, head_x(1, 0) + 2, y - 8)
    tree = score([FOUR + rest(1), FOUR, FOUR], [FOUR, FOUR], [FOUR])
    write(page, tree)
    assert not any(tied(measures(tree)[0]))


def test_a_tie_the_engine_called_a_slur_is_the_tie_alone():
    """13 of an engraved vibraphone piece's ties."""
    page = Page()
    y = four_lines(page)[0]
    curve(page, head_x(0, 3) + 14, head_x(1, 0) + 2, y - 8)
    slur = '<notations><slur number="1" type="{}"/></notations></note>'
    tree = score([3 * note() + note().replace("</note>", slur.format("start")),
                  note().replace("</note>", slur.format("stop")) + 3 * note(), FOUR],
                 [FOUR, FOUR], [FOUR])
    write(page, tree)
    assert tied(measures(tree)[0])[3] == ["start"] and tied(measures(tree)[1])[0] == ["stop"]
    assert not list(tree.iter("slur"))


def test_a_tie_no_curve_is_drawn_for_is_taken_out():
    page = Page()
    y = four_lines(page)[0]
    curve(page, head_x(0, 0) + 14, head_x(0, 1) + 2, y - 8)
    page.boxes.append(("curve", [head_x(0, 0) + 14, y - 18, head_x(0, 1) + 2, y - 6]))
    start = note().replace("<voice>", '<tie type="start"/><voice>').replace(
        "</note>", '<notations><tied type="start"/></notations></note>')
    stop = start.replace("start", "stop")
    tree = score([(start + stop) * 2, FOUR, FOUR], [FOUR, FOUR], [FOUR])
    found = write(page, tree)
    assert tied(measures(tree)[0]) == [["start"], ["stop"], [], []]
    assert "taken out: in bar 1" in found[0]["detail"]


# ------------------------------------------------------------ grace notes

def flagged(page, x, y, size=56.0, crossed=False):
    """A flag on the stem `Page.head` draws, and a slash through it."""
    page.glyph(MUSIC, FLAG, x + 16, y - 3 * SPACE, size)
    page.boxes.append(("flag", [x + 16, y - 3 * SPACE - 6, x + 30, y - 3 * SPACE + 10]))
    if crossed:
        page.layer.strokes.append(vector.Stroke(x + 8, y - 1.5 * SPACE, x + 26, y - 2.5 * SPACE, 1))


def graced(crossed):
    page = Page()
    y = page.line(0, [["~16th", "quarter", "quarter", "quarter", "quarter"],
                      ["eighth"] * 8, 4], first=(4, 4))
    page.line(1, [4, 4], number=4)
    page.line(2, [4], number=6)
    flagged(page, head_x(0, 0, 5), y, 36.0, crossed)
    for n in range(8):
        flagged(page, head_x(1, n, 8), y)
    slashed = note("16th", grace=True).replace("<grace/>", '<grace slash="yes"/>')
    tree = score([slashed + FOUR, note("eighth") * 8, FOUR], [FOUR, FOUR], [FOUR])
    return write(page, tree), measures(tree)[0].find("note")


def test_a_grace_note_has_the_value_of_its_flag_and_no_slash_where_none_is_drawn():
    """14 of a real part's 49 grace notes had a slash the page does not print,
    and 6 were sixteenths under the flag of an eighth."""
    found, grace = graced(False)
    assert grace.find("grace").get("slash") is None and grace.findtext("type") == "eighth"
    assert "no slash, eighth, not 16th" in found[0]["detail"]


def test_a_slash_drawn_through_the_stem_is_kept():
    _found, grace = graced(True)
    assert grace.find("grace").get("slash") == "yes"


# ------------------------------------------------------------ rolled chords

def test_a_wavy_line_with_an_arrowhead_rolls_the_chord_after_it_upwards():
    page = Page()
    y = four_lines(page)[0]
    x = head_x(0, 2)
    page.head(x, y + 2 * SPACE)
    page.tokens.insert(4, page.tokens.pop())
    for k in range(5):
        page.glyph(MUSIC, WAVE, x - 24, y + (2 - 0.9 * k) * SPACE)
        page.boxes.append(("arpeg", [x - 28, y - 30, x - 16, y + 30]))
    page.layer.shapes.append(vector.Box(x - 30, y - 2.6 * SPACE, x - 18, y - 1.8 * SPACE, True))
    low = note().replace("<unpitched>", "<chord/><unpitched>").replace(
        "<display-step>C", "<display-step>F").replace("octave>5", "octave>4")
    tree = score([note() * 3 + low + note(), FOUR, FOUR], [FOUR, FOUR], [FOUR])
    write(page, tree)
    assert [n.find("notations/arpeggiate") is not None and
            n.find("notations/arpeggiate").get("direction")
            for n in measures(tree)[0].findall("note")] == [False, False, "up", "up", False]


# ------------------------------------------------------------ the words

def text(words, x0, y, measure, x1=None, kind="tempo"):
    return {"text": words, "kind": kind, "page": 1, "box": [x0, y - 12, x1 or x0 + 50, y + 12],
            "placement": "above", "measure": measure, "written": True}


def said(words, kind="tempo"):
    return (f'<direction placement="above" id="text-{kind}-1"><direction-type><words>{words}'
            "</words></direction-type></direction>")


def dashes(tree):
    return [(m.get("number"), d.get("type"), list(m).index(node))
            for m in measures(tree) for node in m.findall("direction")
            for d in node.iter("dashes")]


def test_a_dashed_line_after_rit_is_written_to_where_it_ends():
    page = Page()
    y = four_lines(page)[0]
    page.layer.strokes.append(vector.Stroke(head_x(0, 1) + 54, y - 80, LEFT + 2 * WIDE - 6,
                                            y - 80, 1, True))
    tree = score([note() + said("rit.") + note() * 3, FOUR, FOUR], [FOUR, FOUR], [FOUR])
    items = [text("rit.", head_x(0, 1), y - 80, 0)]
    found = write(page, tree, items)
    assert dashes(tree) == [("1", "start", 2), ("2", "stop", 4)]
    assert [d["resolved"] for d in found] == [drawn_signs.DASHED]
    assert "bar 1 to 2" in found[0]["detail"]


def test_a_dashed_line_goes_on_over_the_end_of_a_line_of_music():
    page = Page()
    lines = four_lines(page)
    page.layer.strokes += [
        vector.Stroke(head_x(2, 1) + 54, lines[0] - 80, LEFT + 3 * WIDE, lines[0] - 80, 1, True),
        vector.Stroke(LEFT + 10, lines[1] - 80, head_x(0, 2) - 6, lines[1] - 80, 1, True)]
    tree = score([FOUR, FOUR, note() + said("rall.") + note() * 3], [FOUR, FOUR], [FOUR])
    write(page, tree, [text("rall.", head_x(2, 1), lines[0] - 80, 2)])
    assert [(n, kind) for n, kind, _at in dashes(tree)] == [("3", "start"), ("4", "stop")]
    assert [c.tag for c in measures(tree)[3]][:4] == ["print", "note", "note", "direction"]


def test_a_dashed_line_over_a_multi_bar_rest_stops_where_the_next_bar_starts():
    """Nothing can stand inside such a rest: an engraver breaks it there."""
    page = Page()
    y = page.line(0, [4, ("thick", 2), 4], first=(4, 4))
    page.line(1, [4, 4], number=5)
    page.line(2, [4], number=7)
    page.layer.strokes.append(vector.Stroke(LEFT + WIDE + 60, y - 80, LEFT + 2 * WIDE - 4,
                                            y - 80, 1, True))
    first = ('<attributes><measure-style><multiple-rest>2</multiple-rest></measure-style>'
             "</attributes>" + said("rall."))
    tree = score([FOUR, first + rest(), rest(), FOUR], [FOUR, FOUR], [FOUR])
    found = write(page, tree, [text("rall.", LEFT + WIDE + 5, y - 80, 1)])
    assert [(n, kind) for n, kind, _at in dashes(tree)] == [("2", "start"), ("4", "stop")]
    assert "bar 2 to 3" in found[0]["detail"]


def test_a_dashed_line_after_no_words_is_an_open_doubt():
    page = Page()
    y = four_lines(page)[0]
    page.layer.strokes.append(vector.Stroke(head_x(1, 1), y - 80, head_x(1, 3), y - 80, 1, True))
    tree = score([FOUR, FOUR, FOUR], [FOUR, FOUR], [FOUR])
    found = write(page, tree)
    assert dashes(tree) == [] and [d["resolved"] for d in found] == [""]


def test_words_that_start_just_before_a_barline_are_the_next_bars():
    """The first engine's box of the bar ended past the barline drawn."""
    page = Page()
    y = four_lines(page)[0]
    tree = score([said("sempre piano", "expression") + FOUR, FOUR, FOUR], [FOUR, FOUR], [FOUR])
    items = [text("sempre piano", LEFT + WIDE - SPACE, y - 60, 0, kind="expression")]
    found = write(page, tree, items)
    assert measures(tree)[0].find("direction") is None
    assert measures(tree)[1].findtext("direction/direction-type/words") == "sempre piano"
    assert items[0]["measure"] == 1 and found[0]["resolved"] == drawn_signs.MOVED


def test_words_moved_to_another_bar_stand_at_the_note_they_are_printed_over():
    """Two instruments of one bar, over its second and fourth beat, both came
    to stand at the first; and the tempo stood there twice (2027-01-01)."""
    page = Page()
    y = four_lines(page)[0]
    tempo = said("Lively", "tempo")
    tree = score([said("Hi-Hat", "instrument") + tempo + FOUR, tempo + FOUR, FOUR], [FOUR, FOUR], [FOUR])
    items = [text("Hi-Hat", LEFT + 1.6 * WIDE, y - 60, 0, kind="instrument"),
             text("Lively", LEFT + WIDE + SPACE, y - 80, 0, kind="tempo")]
    write(page, tree, items)
    bar = [child.findtext("direction-type/words") or child.tag for child in measures(tree)[1]]
    assert bar.count("Lively") == 1 and measures(tree)[0].find("direction") is None
    assert bar.index("Hi-Hat") > bar.index("note")


# ------------------------------------------------------------ a line and its text

LINE = ('<direction placement="above" id="text-tempo-1"><direction-type><words>rit.</words>'
        '</direction-type><direction-type><dashes type="start" number="1"/></direction-type>'
        "</direction>")
END = ('<direction placement="above" id="text-tempo-2"><direction-type>'
       '<dashes type="stop" number="1"/></direction-type></direction>')


def test_the_end_of_a_dashed_line_is_no_text_and_goes_with_its_text():
    tree = score([LINE + FOUR, FOUR + END, FOUR])
    assert texts.of_bar(measures(tree)[1]) == []
    assert texts.spelled(texts.of_bar(measures(tree)[0])[0]) == "rit."
    staff_text.without(tree, ["tempo"])
    assert dashes(tree) == []


def test_an_end_that_has_lost_its_other_end_is_taken_out():
    tree = score([FOUR + END, LINE + FOUR, LINE + FOUR, FOUR + END])
    staff_text.mend_lines(tree)
    assert [(n, kind) for n, kind, _at in dashes(tree)] == [("3", "start"), ("4", "stop")]
    assert measures(tree)[1].findtext("direction/direction-type/words") == "rit."


def test_words_written_anew_keep_their_dashed_line():
    old = ET.fromstring(LINE)
    fresh = texts.rewritten(old, "rall. 1/4 = 60", "tempo", "above")
    assert [c[0].tag for c in fresh.findall("direction-type")][-1] == "dashes"
    assert texts.spelled(fresh) == "rall. ♩ = 60"


# --------------------------------------------- two notes a step apart, let ring, repeats

def seconds(page, row, bar, at):
    """Two heads a step apart on one stem, the upper beside it."""
    x, y = head_x(bar, at), TOP + row * 300.0
    page.head(x + 15, y - SPACE / 2)
    return x, y


def pitched(step):
    return note().replace("<display-step>C<", f"<display-step>{step}<")


def test_both_ties_between_two_notes_a_step_apart_are_written():
    """The upper head stands beside the stem, so its tie begins a head's width
    further in and ends where the next two heads begin.  Every such tie of a
    real part had one of its two curves left out."""
    page = Page()
    four_lines(page)
    for bar, at in ((0, 3), (1, 0)):
        x, y = seconds(page, 0, bar, at)
    curve(page, head_x(0, 3) + 14, head_x(1, 0) + 2, y + 8)
    curve(page, head_x(0, 3) + 29, head_x(1, 0) + 2, y - SPACE / 2 - 8)
    two = note() + pitched("D").replace("<note>", "<note><chord/>")
    tree = score([3 * note() + two, two + 3 * note(), FOUR], [FOUR, FOUR], [FOUR])
    write(page, tree)
    assert tied(measures(tree)[0])[3:] == [["start"], ["start"]]
    assert tied(measures(tree)[1])[:2] == [["stop"], ["stop"]]


def test_a_short_curve_that_leads_to_no_note_lets_it_ring():
    page = Page()
    y = page.line(0, [1, "rest", 4], first=(4, 4))
    page.line(1, [4, 4], number=4)
    page.line(2, [4], number=6)
    curve(page, head_x(0, 0) + 20, head_x(0, 0) + 62, y - 14)
    tree = score([note("whole"), rest(), FOUR], [FOUR, FOUR], [FOUR])
    found = write(page, tree)
    assert tied(measures(tree)[0]) == [["let-ring"]]
    assert not measures(tree)[0].findall("note/tie")            # nothing is held on to
    assert "let it ring" in found[0]["detail"]
    assert write(page, tree) == []                              # and once is enough


REPEATED = '<barline location="right"><bar-style>light-heavy</bar-style><repeat direction="backward"/></barline>'


def ending(page, dots):
    """The end of the last line: a thin line and a thick one, with or without dots."""
    x, y = LEFT + WIDE, TOP + 2 * 300.0
    page.layer.boxes.append(vector.Box(x + 6, y - 2 * SPACE, x + 13, y + 2 * SPACE, True))
    for k in (-0.5, 0.5) if dots else ():
        page.glyph(MUSIC, 700, x - 10, y + k * SPACE, wide=5.0)


def test_a_repeat_with_no_dots_on_the_page_is_taken_out():
    """The last barline of a real part was one, and the piece was played twice."""
    for dots in (False, True):
        page = Page()
        four_lines(page)
        ending(page, dots)
        tree = score([FOUR, FOUR, FOUR], [FOUR, FOUR], [FOUR + REPEATED])
        found = write(page, tree)
        assert bool(list(tree.iter("repeat"))) == dots
        assert [d["resolved"] for d in found] == ([] if dots else [drawn_signs.UNREPEATED])
        assert measures(tree)[5].findtext("barline/bar-style") == "light-heavy"


def test_a_curve_to_nothing_as_long_as_a_splash_cymbals_lets_it_ring():
    """The splash cymbal's curve on the last line of the owner's second part is
    5.72 spaces long, past the 5 the rule allowed, and was left out silently."""
    page = Page()
    y = page.line(0, [1, "rest", 4], first=(4, 4))
    page.line(1, [4, 4], number=4)
    page.line(2, [4], number=6)
    curve(page, head_x(0, 0) + 20, head_x(0, 0) + 20 + 5.7 * SPACE, y - 14)
    tree = score([note("whole"), rest(), FOUR], [FOUR, FOUR], [FOUR])
    write(page, tree)
    assert tied(measures(tree)[0]) == [["let-ring"]]


# ------------------------------------------------------------ pedal brackets

def bracket(page, x0, x1, y, start=True, stop=True, tick=0.5 * SPACE):
    """A level line under a staff with upright ticks going up from its ends."""
    page.layer.strokes.append(vector.Stroke(x0, y, x1, y, 1.4))
    for x, has in ((x0, start), (x1, stop)):
        if has:
            page.layer.strokes.append(vector.Stroke(x, y - tick, x, y, 1.4))


def pedals(measure):
    return [(list(measure).index(node), p.get("type"), p.get("line"), p.get("sign"))
            for node in measure.findall("direction") for p in node.iter("pedal")]


def test_a_bracket_under_the_staff_is_a_pedal_line_from_its_first_tick_to_its_last():
    """The vibraphone of the owner's second part: 25 brackets under the staff
    with no "Ped." sign, none of them in the file and nothing said."""
    page = Page()
    y = four_lines(page)[0]
    bracket(page, head_x(0, 1) - 4, LEFT + 2 * WIDE - 20, y + 5 * SPACE)
    tree = score([FOUR, FOUR, FOUR], [FOUR, FOUR], [FOUR])
    found = write(page, tree)
    first, second = measures(tree)[:2]
    assert pedals(first) == [(2, "start", "yes", "no")]        # before the second note
    assert pedals(second) == [(4, "stop", "yes", "no")]        # after the last
    assert [d["resolved"] for d in found] == [drawn_signs.PEDALLED]
    assert "bars 1 to 2" in found[0]["detail"]


def test_a_pedal_bracket_goes_on_over_the_end_of_a_line():
    page = Page()
    lines = four_lines(page)
    bracket(page, head_x(2, 2) - 4, LEFT + 3 * WIDE, lines[0] + 5 * SPACE, stop=False)
    bracket(page, LEFT + 40, head_x(0, 2) - 4, lines[1] + 5 * SPACE, start=False)
    tree = score([FOUR, FOUR, FOUR], [FOUR, FOUR], [FOUR])
    write(page, tree)
    assert [p[1] for p in pedals(measures(tree)[2])] == ["start"]
    assert [p[1] for p in pedals(measures(tree)[3])] == ["stop"]
    assert [c.tag for c in measures(tree)[3]][:4] == ["print", "note", "note", "direction"]


def test_the_two_halves_of_a_tuplets_bracket_under_the_staff_are_no_pedal():
    """Four lines of the owner's second part were the halves of two 5s'
    brackets, the 5 between them."""
    page = Page()
    y = four_lines(page)[0]
    under = y + 5 * SPACE
    bracket(page, head_x(0, 0), head_x(0, 2) - 10, under, stop=False)
    bracket(page, head_x(0, 2) + 20, head_x(0, 3) + 16, under, start=False)
    tree = score([FOUR, FOUR, FOUR], [FOUR, FOUR], [FOUR])
    assert write(page, tree) == []                    # facing each other across a gap
    page.glyph("Text", ord("5"), head_x(1, 2), under + 4)
    bracket(page, head_x(1, 0), head_x(1, 3) + 16, under)
    assert write(page, tree) == [] and not list(tree.iter("pedal"))   # a digit at its height


def test_a_triplets_3_on_a_pedal_line_does_not_make_it_a_tuplets_bracket():
    """Bar 422 of both of the owner's parts: a 3 under a beam stands on the
    pedal line, once near its end and once in its middle, with fourteen heads
    under the line."""
    page = Page()
    y = four_lines(page)[0]
    under = y + 5 * SPACE
    bracket(page, head_x(0, 0) - 4, LEFT + 3 * WIDE - 20, under)
    page.glyph("Text", ord("3"), head_x(1, 1), under + 4)
    tree = score([FOUR, FOUR, FOUR], [FOUR, FOUR], [FOUR])
    found = write(page, tree)
    assert [d["resolved"] for d in found] == [drawn_signs.PEDALLED]
    assert "bars 1 to 3" in found[0]["detail"]


def test_a_box_drawn_under_the_staff_is_no_pedal():
    """Closed over its ticks it is an outline: on the engraved pieces the
    unguarded rule wrote pedals round 36 bars of 9 pieces that have none."""
    page = Page()
    y = four_lines(page)[0]
    under = y + 5 * SPACE
    bracket(page, head_x(0, 1) - 4, LEFT + 2 * WIDE - 20, under)
    page.layer.strokes.append(vector.Stroke(head_x(0, 1) - 4, under - 0.5 * SPACE,
                                            LEFT + 2 * WIDE - 20, under - 0.5 * SPACE, 1.4))
    tree = score([FOUR, FOUR, FOUR], [FOUR, FOUR], [FOUR])
    assert write(page, tree) == [] and not list(tree.iter("pedal"))


def test_a_pedal_bracket_whose_bar_is_not_known_is_an_open_doubt():
    page = Page()
    y = four_lines(page)[0]
    bracket(page, head_x(0, 1) - 4, head_x(0, 3) + 30, y + 5 * SPACE)
    tree = score([note() + rest(3), FOUR, FOUR], [FOUR, FOUR], [FOUR])
    found = write(page, tree)
    assert not list(tree.iter("pedal"))
    assert [(d["resolved"], d["measure"]) for d in found] == [("", 0)]
    assert "pedal line" in found[0]["detail"]


def test_a_pedal_whose_stop_cannot_be_placed_leaves_no_start_behind():
    """Both ends or neither: a start alone runs the pedal to the end of the
    piece.  The second part's 552-554 stops before a rest the file holds
    invisibly."""
    page = Page()
    y = four_lines(page)[0]
    bracket(page, head_x(0, 1) - 4, head_x(1, 1) - 4, y + 5 * SPACE)
    tree = score([FOUR, note() + rest(3), FOUR], [FOUR, FOUR], [FOUR])
    kept = measures(tree)[0].findall("note")
    found = write(page, tree)
    assert not list(tree.iter("pedal"))
    assert measures(tree)[0].findall("note") == kept          # the very same notes
    assert [d["resolved"] for d in found] == [""]


def test_a_pedal_the_file_has_is_left_as_it_is():
    """The first engine reads a line that starts with a "Ped." sign itself."""
    page = Page()
    y = four_lines(page)[0]
    bracket(page, head_x(0, 1) - 4, LEFT + WIDE - 20, y + 5 * SPACE, start=False)
    had = ('<direction placement="below"><direction-type><pedal type="start" line="yes"/>'
           "</direction-type></direction>")
    tree = score([had + FOUR, FOUR, FOUR], [FOUR, FOUR], [FOUR])
    assert write(page, tree) == []
    assert len(list(tree.iter("pedal"))) == 1


def test_words_over_the_first_bar_of_a_line_leave_the_last_bar_of_the_line_before():
    """"Splash" over the first bar of the last line of the owner's second
    part was written in the last bar of the line before."""
    page = Page()
    lines = four_lines(page)
    tree = score([FOUR, FOUR, said("Splash", "instrument") + FOUR], [FOUR, FOUR], [FOUR])
    items = [text("Splash", LEFT + 60, lines[1] - 3 * SPACE, 2, kind="instrument")]
    found = write(page, tree, items)
    assert measures(tree)[2].find("direction") is None
    assert measures(tree)[3].findtext("direction/direction-type/words") == "Splash"
    assert items[0]["measure"] == 3 and found[0]["resolved"] == drawn_signs.MOVED
