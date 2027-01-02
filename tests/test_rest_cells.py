"""What stands between two barlines where the page prints a rest of many bars.

A thick line fills its bar: on 14 of the owner's scans the first engine took
the line for the staff's and the number over it for a note, or ran two such
rests into one bar (2026-12-31).  The number is handed in here; the lines are
drawn, since the rule looks for them in the picture.
"""
from xml.etree import ElementTree as ET

import numpy as np

from sheeets import frame, rest_cells, rest_counts, witness
from sheeets.transcribe import PageRead

TOP, SPACE = 100, 10                    # a staff from 100 to 140


def token(cls, x0, x1, y0=TOP, y1=TOP + 4 * SPACE, p=1.0, **more):
    return {"real": {"det": p, "p": p}, "cls": {"v": cls, "det": cls}, "box": [x0, y0, x1, y1], **more}


def barline(x):
    return token("barLine_single", x - 1, x + 1)


def number_as_note(x):
    """A count over the staff's top line, read as a whole note."""
    return token("note_whole", x - 7, x + 7, TOP - 12, TOP + 8, pos={"v": 9}, voice={"v": 1})


def head(x):
    return token("note_quarter", x - 6, x + 6, TOP + 25, TOP + 35, pos={"v": 0}, voice={"v": 1})


def picture(*thick, width=1000):
    page = np.full((300, width), 255, dtype=np.uint8)
    for k in range(5):
        page[TOP + k * SPACE, 10:width - 10] = 0
    for x0, x1 in thick:
        page[TOP + 2 * SPACE - 3:TOP + 2 * SPACE + 4, x0:x1] = 0
    return page


def reading(bars):
    """bars: (left, right, tokens) each, one staff on one line."""
    tokens, i = {}, 0
    for k, (x0, x1, inside) in enumerate(bars):
        opens = {"v": "perc" if k == 0 else None}
        for t in [token("measure", x0, x1, clef=opens), *inside, barline(x1)]:
            tokens[str(i)] = t
            i += 1
    return {"tokens": tokens, "staves": 1, "systems": 1}


NOTE = ("<note><pitch><step>C</step><octave>5</octave></pitch><duration>4</duration>"
        "<voice>1</voice><type>whole</type></note>")
REST = '<note><rest measure="yes"/><duration>4</duration><voice>1</voice></note>'
DOUBLE = '<barline location="right"><bar-style>light-light</bar-style></barline>'


def score(*measures, staves=1):
    head = ("<attributes><divisions>1</divisions><time><beats>4</beats><beat-type>4</beat-type></time>"
            + (f"<staves>{staves}</staves>" if staves > 1 else "") + "</attributes>")
    inner = "".join(f'<measure number="{k + 1}">{head if k == 0 else ""}{m}</measure>'
                    for k, m in enumerate(measures))
    return ET.ElementTree(ET.fromstring(
        '<score-partwise version="4.0"><part-list><score-part id="P1"><part-name>P</part-name>'
        f'</score-part></part-list><part id="P1">{inner}</part></score-partwise>'))


def numbers(answers):
    def read(_gray, box, _top, _space, **_):
        return answers.get(int(round((box[0] + box[2]) / 200.0)))      # by the hundred its middle is in
    return read


def written(tree, bars, page, answers, drawn=None):
    measures = len(tree.getroot().find("part").findall("measure"))
    doubts, put = rest_counts.as_printed(
        tree, [PageRead(page=1, first_measure=0, measures=measures, parts=1)],
        {1: reading(bars)}, {1: page}, numbers(answers), drawn={1: drawn} if drawn else None)
    return tree.getroot().find("part").findall("measure"), doubts, put


def test_a_number_read_as_a_note_over_a_thick_line_is_that_many_bars_of_rest():
    """An 11 over a rest came back as one bar of a whole note."""
    tree = score(NOTE, NOTE, NOTE)
    bars = [(10, 300, [head(150)]), (300, 700, [number_as_note(500)]), (700, 990, [head(850)])]
    now, doubts, put = written(tree, bars, picture((340, 660)), {5: 11})
    assert len(now) == 13 and put == [(1, 10)]
    assert now[1].findtext("attributes/measure-style/multiple-rest") == "11"
    assert all(n.find("rest") is not None for m in now[1:12] for n in m.findall("note"))
    assert now[12].find("note/pitch") is not None and now[12].get("number") == "13"
    assert [d["resolved"] for d in doubts] == [rest_counts.RESOLVED]
    assert "notes in it" in doubts[0]["detail"]


def test_two_rests_run_into_one_bar_are_two_rests():
    """An 8 and a 2, the barline between them missed, came as one bar; a 4 and
    a 5 as a rest of 55."""
    tree = score(NOTE, REST + DOUBLE, NOTE)
    bars = [(10, 200, [head(100)]),
            (200, 800, [token("multiRest", 240, 460, 115, 125), barline(500), token("multiRest", 540, 760, 115, 125)]),
            (800, 990, [head(900)])]
    now, doubts, put = written(tree, bars, picture((240, 460), (540, 760)), {3: 8, 4: 8, 6: 2, 7: 2, 5: 82})
    assert put == [(1, 9)] and len(now) == 12
    assert [now[k].findtext("attributes/measure-style/multiple-rest") for k in (1, 9)] == ["8", "2"]
    assert [d["measure"] for d in doubts] == [1, 9]
    # the reading has no bar of its own for the second: whoever lines them up has to know
    assert [m.get("id") is not None and m.get("id").startswith(witness.PUT_IN) for m in now].count(True) == 1
    assert witness.printed_bars(tree.getroot().find("part"), 0, 12) == [0, 1, 11]
    # the double bar the page prints after them stays after them
    assert now[10].find("barline") is not None and now[1].find("barline") is None


def _two_times(then):
    tree = score(NOTE, REST, NOTE)
    bars = [(10, 200, [head(100)]),
            (200, 800, [token("multiRest", 240, 460, 115, 125), barline(500), token("meterSig_3_4", 508, 522),
                        token("mRest_measure", 640, 655, 110, 116)]),
            (800, 990, [*then, head(900)])]
    return written(tree, bars, picture((240, 460)), {3: 5, 4: 5})


def test_the_second_rest_keeps_the_time_signature_printed_before_it():
    """Five bars in 2/4 and one in 3/4 came out as six alike (2027-01-02)."""
    now, doubts, _put = _two_times([token("meterSig_4_4", 808, 822)])
    assert len(now) == 8 and [m.findtext("attributes/time/beats") for m in now[5:]] == [None, "3", "4"]
    assert [m.findtext("note/duration") for m in now[5:]] == ["4", "3", "4"]
    assert [d["resolved"] for d in doubts if d["kind"] == "printed-signature"] == [frame.SET_TIME]


def test_the_time_is_not_written_where_what_comes_after_is_not_known():
    now, doubts, _put = _two_times([])
    assert all(m.find("attributes/time") is None for m in now[1:])
    assert not [d for d in doubts if d["kind"] == "printed-signature"]


def test_a_real_note_in_the_bar_leaves_it_alone():
    tree = score(NOTE, NOTE)
    bars = [(10, 300, [head(150)]), (300, 990, [number_as_note(640), head(400)])]
    now, doubts, put = written(tree, bars, picture((330, 960)), {6: 11})
    assert (len(now), doubts, put) == (2, [], [])


def test_a_thick_line_whose_number_is_not_read_is_a_rest_and_said():
    tree = score(NOTE, NOTE)
    bars = [(10, 300, [head(150)]), (300, 990, [number_as_note(645)])]
    now, doubts, put = written(tree, bars, picture((330, 960)), {})
    assert len(now) == 2 and now[1].find("note/rest") is not None
    assert [d["kind"] for d in doubts] == [rest_counts.UNREAD]


def test_the_pieces_of_a_worn_line_in_one_sign_are_one_rest():
    """A rest of 8 was white for a space's width and came out as two rests
    whose numbers were not read; of a rest of 11 the left three quarters were
    left, and a 1 was read over its middle (2027-01-01)."""
    def over(box):
        asked.append((round(box[0]), round(box[2])))
        return 8 if abs((box[0] + box[2]) / 2 - 300) < 15 else None

    sign = token("multiRest", 198, 402, TOP + 5, TOP + 35)
    for worn in ([(200, 260), (275, 400)], [(200, 345)]):
        asked = []
        cells = rest_cells.of_bar([sign, barline(420)], 180, TOP, SPACE, worn, over)
        assert [cell.count for cell in cells] == [8] and len(asked) == 1
    two = [token("multiRest", 198, 262, TOP + 5, TOP + 35), token("multiRest", 273, 402, TOP + 5, TOP + 35)]
    assert len(rest_cells.of_bar([*two, barline(420)], 180, TOP, SPACE, [(200, 260), (275, 400)], over)) == 2


def test_a_number_only_one_reader_vouches_for_is_written_and_asked_about():
    """tesseract reads a copyist's 3 as a 5 and is sure of it; the shapes know
    fonts only.  Two such rests of 5 stood for rests of 3, said by nothing."""
    tree = score(NOTE, NOTE, NOTE)
    bars = [(10, 300, [head(150)]), (300, 700, [number_as_note(500)]), (700, 990, [head(850)])]
    now, doubts, put = written(tree, bars, picture((340, 660)), {5: rest_counts.ByOne(5)})
    assert put == [(1, 4)] and now[1].findtext("attributes/measure-style/multiple-rest") == "5"
    assert [(d["kind"], d["resolved"]) for d in doubts] == [(rest_counts.DIFFERS, "")]
    assert "a rest of 5 bars here" in doubts[0]["detail"]


def test_a_line_the_printed_numbers_prove_is_left_to_the_drawing():
    """Cut first with counts off the picture, a page of a percussion part could
    no longer be lined up with its drawing, and rests of 8 and 4 were lost."""
    def run(proved):
        tree = score(NOTE, REST)
        bars = [(10, 300, [head(150)]),
                (300, 990, [token("multiRest", 340, 560, 115, 125), barline(600),
                            token("multiRest", 640, 960, 115, 125)])]
        line = (120.0, 10.0, [(10, 300, 1), (300, 600, 3), (600, 990, 5)], proved)
        return written(tree, bars, picture((340, 560), (640, 960)), {4: 3, 5: 3, 8: 5}, [line])[2]
    assert run(True) == [] and run(False) == [(1, 7)]


def test_a_number_the_picture_does_not_give_is_the_drawings():
    tree = score(NOTE, NOTE)
    bars = [(10, 300, [head(150)]), (300, 990, [number_as_note(645)])]
    line = (120.0, 10.0, [(10, 300, 1), (300, 990, 14)], False)
    now, doubts, put = written(tree, bars, picture((330, 960)), {}, [line])
    assert put == [(1, 13)] and [d["resolved"] for d in doubts] == [rest_counts.RESOLVED]


def test_a_bar_of_one_rest_run_into_a_long_one_is_two_rests():
    tree = score(REST, NOTE)
    bars = [(10, 700, [token("mRest_measure", 140, 160, 110, 118), barline(300),
                       token("multiRest", 340, 660, 115, 125)]), (700, 990, [head(850)])]
    now, _doubts, put = written(tree, bars, picture((340, 660)), {5: 8})
    assert put == [(0, 8)] and len(now) == 10
    assert now[1].findtext("attributes/measure-style/multiple-rest") == "8"
    assert now[0].find("attributes/measure-style") is None


def test_no_thick_line_and_nothing_is_said():
    tree = score(REST, NOTE)
    bars = [(10, 500, [token("mRest_measure", 240, 260, 110, 118)]), (500, 990, [head(800)])]
    assert written(tree, bars, picture(), {})[1:] == ([], [])


def test_the_cells_of_a_bar_with_a_double_barline_after_it():
    tokens = [number_as_note(200), barline(395), barline(400)]
    assert rest_cells.of_bar(tokens, 10, TOP, SPACE, [(40, 360)], lambda _box: 7) == \
        [rest_cells.Cell(7, (40.0, 117.0, 360.0, 123.0))]


def test_one_players_two_staves_rest_together():
    """A part of two staves lost every count: only parts of one staff were
    looked at (a keyboard part of the owner's, 8 bars and 2)."""
    two = REST + '<backup><duration>4</duration></backup>' + REST.replace(
        "<voice>1</voice>", "<voice>5</voice><staff>2</staff>")
    tree = score(two, two, staves=2)
    tokens, i = {}, 0
    page = np.full((500, 1000), 255, dtype=np.uint8)
    for down in (0, 200):
        for k in range(5):
            page[TOP + down + k * SPACE, 10:990] = 0
        page[TOP + down + 17:TOP + down + 24, 340:660] = 0
        for x0, x1, inside in ((10, 300, "mRest_measure"), (300, 990, "multiRest")):
            for t in (token("measure", x0, x1, clef={"v": "G2" if x0 == 10 else None}),
                      token(inside, 340 if x0 == 300 else 140, 660 if x0 == 300 else 160, 115, 125),
                      barline(x1)):
                t["box"][1] += down
                t["box"][3] += down
                tokens[str(i)] = t
                i += 1
    said = {(5, 0): 8}                   # the number stands over the upper staff only
    doubts, put = rest_counts.as_printed(
        tree, [PageRead(page=1, first_measure=0, measures=2, parts=1)],
        {1: {"tokens": tokens, "staves": 2, "systems": 1}}, {1: page},
        lambda _g, box, top, _s, **_: said.get((int(round((box[0] + box[2]) / 200)), int(top > 200))))
    now = tree.getroot().find("part").findall("measure")
    assert put == [(1, 7)] and len(now) == 9
    assert all(len(m.findall("note")) == 2 for m in now)


def test_a_rest_of_two_staves_that_cannot_be_written_is_said():
    """A book of parts read as one part of two staves lost 800 bars of rest and
    said nothing: its page did not line up with the file."""
    two = REST + '<backup><duration>4</duration></backup>' + REST.replace(
        "<voice>1</voice>", "<voice>5</voice><staff>2</staff>")
    tree = score(two, two, two, staves=2)
    page = np.full((500, 1000), 255, dtype=np.uint8)
    tokens, i = {}, 0
    for down in (0, 200):
        for k in range(5):
            page[TOP + down + k * SPACE, 10:990] = 0
        page[TOP + down + 17:TOP + down + 24, 340:660] = 0
        # the bar with the rest has no box of its own, on either staff
        tokens[str(i)] = token("measure", 700, 990, TOP + down, TOP + down + 40, clef={"v": "G2"})
        i += 1
    for k in range(5):                              # a line of one staff over them
        page[20 + k * SPACE, 10:990] = 0
    tokens[str(i)] = token("measure", 10, 990, 20, 60, clef={"v": "G2"})
    doubts, put = rest_counts.as_printed(
        tree, [PageRead(page=1, first_measure=0, measures=3, parts=1)],
        {1: {"tokens": tokens, "staves": 3, "systems": 1}}, {1: page},
        drawn={1: [(120.0, 10.0, [(10, 990, 4)], False)]})
    assert put == [] and [(d["kind"], d["measure"]) for d in doubts] == [(rest_counts.UNREAD, None)]
    assert "with 4 for it" in doubts[0]["detail"]


def test_a_rest_written_in_is_not_also_said_to_have_no_sign():
    tree = score(NOTE, NOTE)
    bars = [(10, 300, [head(150)]), (300, 990, [number_as_note(645)])]
    line = (120.0, 10.0, [(10, 300, 1), (300, 990, 14)], False)
    doubts, put = rest_counts.as_printed(
        tree, [PageRead(page=1, first_measure=0, measures=2, parts=1)],
        {1: reading(bars)}, {1: picture((330, 960))}, drawn={1: [line]})
    assert put == [(1, 13)] and [d["kind"] for d in doubts] == [rest_counts.KIND]


def test_signs_with_no_place_do_not_put_the_rest_before_into_the_next_bar():
    """A double barline and the whole note after it that the page's boxes had
    no place for: the next bar seemed to begin a bar too early, held the thick
    line of the rest before it and no note, and a cymbal was written over as
    that rest (2027-01-01)."""
    tree = score(REST, NOTE, REST)
    sheet = reading([(10, 300, [token("multiRest", 60, 250)]), (300, 600, [number_as_note(450)]),
                     (600, 900, [token("multiRest", 650, 850)])])
    unplaced = [t for t in sheet["tokens"].values() if t["cls"]["v"] in ("note_whole", "barLine_single")][:2]
    assert [t["cls"]["v"] for t in unplaced] == ["barLine_single", "note_whole"]
    for t in unplaced:
        del t["box"]
    rest_counts.as_printed(tree, [PageRead(1, 0, 3, 1)], {1: sheet}, {1: picture((60, 250), (650, 850))},
                           read=numbers({2: 2, 1: 2, 8: 2, 7: 2}))
    held = [[n.find("rest") is None for n in m.findall("note")] for m in tree.getroot().find("part")]
    assert sum(map(any, held)) == 1


def test_a_bar_whose_barline_has_no_place_ends_after_what_was_read_in_it():
    tokens = [token("multiRest", 60, 250), token("dynam_f", 400, 420)]
    assert rest_cells.end_of(tokens, 10.0, []) == 250
    assert rest_cells.end_of(tokens, 10.0, [300.0]) == 300


def test_a_number_read_as_a_note_with_no_place_leaves_its_thick_line_a_rest():
    """Three right rests of the owner's parts are so (2027-01-01)."""
    number = number_as_note(155)
    del number["box"]
    tokens = [number, barline(300)]
    thick, read = [(60, 250)], lambda box: 8
    assert [c.count for c in rest_cells.of_bar(tokens, 10, TOP, SPACE, thick, read)] == [8]
    beside = [number, barline(300), token("mRest_measure", 440, 460), barline(600)]
    assert rest_cells.of_bar(beside, 10, TOP, SPACE, thick, read) is None


def leaning(*thick, down=4, width=1000):
    """The same page with its thick lines leaning `down` pixels over their length."""
    page = picture(width=width)
    for x0, x1 in thick:
        for x in range(x0, x1):
            y = TOP + 2 * SPACE - down + round(2 * down * (x - x0) / (x1 - x0))
            page[y - 3:y + 4, x] = 0
    return page


def test_a_leaning_thick_line_is_followed_where_the_bar_was_not_told():
    """Rests of 4, 4 and 3 in one bar: the page leaned, the first thick line
    was not seen, and the bar stayed two whole notes (2027-01-01)."""
    tree = score(NOTE, NOTE)
    bars = [(10, 600, [token("clef_perc", 12, 30), barline(300), number_as_note(450)]), (600, 980, [head(700)])]
    page = np.minimum(leaning((50, 260)), picture((350, 550)))
    measures, _doubts, _put = written(tree, bars, page, {2: 4, 4: 3})
    assert len(measures) == 8
    assert [m.findtext("attributes/measure-style/multiple-rest") for m in measures[:5]] == [
        "4", None, None, None, "3"]


def test_a_final_barline_gives_the_staff_where_the_line_has_no_other():
    assert rest_cells.staff([token("barLine_final", 500, 510)]) == (TOP, SPACE)
    assert rest_cells.staff([token("barLine_final", 500, 510, y1=TOP + 60), barline(300)]) == (TOP, SPACE)


def test_what_stands_on_another_line_of_the_page_is_not_in_the_bar():
    """The reader's sign paired with a box 90 spaces up the page."""
    far = token("note_whole", 440, 460, TOP - 90 * SPACE, TOP - 88 * SPACE)
    cells = rest_cells.of_bar([far, barline(600)], 10, TOP, SPACE, [(350, 550)], lambda box: 8)
    assert [cell.count for cell in cells] == [8]


def test_rests_a_copyist_drew_as_two_blocks_are_said():
    """An 8 between two blocks was a chord of whole notes, a 5 a bar of two half rests, and nothing was said."""
    def block(x):
        return token("rest_half", x - 6, x + 6, TOP + 30, TOP + 41)
    def low_rest(x):                       # a second voice's half rest
        return token("rest_half", x - 6, x + 6, TOP + 34, TOP + 40)
    bars = [(10, 300, [token("clef_perc", 12, 30), block(90), number_as_note(155), block(220)]),
            (300, 600, [block(390), block(510)]), (600, 980, [head(700), low_rest(680), low_rest(900)])]
    now, doubts, put = written(score(NOTE, REST, NOTE), bars, picture(), {})
    assert [(d["measure"], d["kind"], d["resolved"]) for d in doubts] == [
        (0, rest_counts.UNREAD, ""), (1, rest_counts.UNREAD, "")]
    assert len(now) == 3 and now[0].find("note/pitch") is not None      # said, not changed
    bars[1] = (300, 600, [head(450)])
    assert written(score(NOTE, NOTE, NOTE), bars, picture(), {})[1] == []      # one alone may be anything
