"""One engine writes the file and another checks it.  Stand-in engines only."""

import json
from pathlib import Path
from xml.etree import ElementTree as ET

import numpy as np
import pytest
from PIL import Image

from sheeets import notes, two_engines as two
from tests.test_notes import note
from tests.test_transcribe import BAR, Canned, page


def other_bar():
    return note("C") + note("D") + note("E") + note("G")


@pytest.fixture
def scan(tmp_path):
    folder = tmp_path / "scan"
    folder.mkdir()
    Image.fromarray(np.full((120, 90), 255, dtype="uint8")).save(folder / "a.png")
    return folder


def run(scan, tmp_path, first, second):
    return two.read_with_two_engines(
        scan, tmp_path / "out.musicxml", first=first, second=second,
        readings=["plain"], workdir=tmp_path / "work", preview=False)


def test_a_bar_the_engines_read_differently_is_listed_and_one_they_agree_on_is_not(scan, tmp_path):
    """Of 377 real piano bars the engines agreed on 90 and all 90 were right;
    all 161 bars the first engine got wrong were bars they differed on."""
    first = Canned({"page001": page([BAR, BAR])})
    second = Canned({"page001": page([BAR, other_bar()])})
    result = run(scan, tmp_path, first, second)
    listed = [d for d in result.doubts if d.kind == two.ENGINES_DIFFER]
    assert [d.measure for d in listed] == [1]
    assert "audiveris" in listed[0].suggestions[0]
    assert (result.compared, result.agreed) == (2, 1)


def test_the_file_holds_the_first_engine_even_where_the_second_adds_up_and_it_does_not(scan, tmp_path):
    """Swapping such bars in scored 0.867 against 0.868 for leaving them."""
    short = note("C") + note("D") + note("E")
    first = Canned({"page001": page([short])})
    second = Canned({"page001": page([BAR])})
    result = run(scan, tmp_path, first, second)
    assert len(notes.staves(ET.parse(result.musicxml))[0].bars[0].notes) == 3


def test_when_the_second_engine_reads_nothing_the_file_says_it_was_not_checked(scan, tmp_path):
    result = run(scan, tmp_path, Canned({"page001": page([BAR])}), Canned({"page001": None}))
    assert Path(result.musicxml).exists() and result.compared == 0
    assert any("no bar has been checked" in w for w in result.warnings)


def test_when_the_first_engine_reads_nothing_the_second_writes_the_file(scan, tmp_path):
    result = run(scan, tmp_path, Canned({"page001": None}), Canned({"page001": page([BAR])}))
    assert result.measures == 1 and Path(result.musicxml).exists()


def test_a_different_number_of_staves_is_said_once_and_compares_nothing(scan, tmp_path):
    first = Canned({"page001": page([BAR], [BAR])})
    second = Canned({"page001": page([BAR])})
    result = run(scan, tmp_path, first, second)
    listed = [d for d in result.doubts if d.kind == two.ENGINES_DIFFER]
    assert len(listed) == 1 and listed[0].measure is None and result.compared == 0


def _drums(*heads):
    """One 4/4 bar of unpitched quarter notes on the top line, with these heads."""
    body = "".join(
        "<note><unpitched><display-step>F</display-step><display-octave>5</display-octave>"
        f"</unpitched><duration>4</duration><voice>1</voice><type>quarter</type>"
        + (f"<notehead>{h}</notehead>" if h else "") + "<stem>up</stem></note>" for h in heads)
    return ET.ElementTree(ET.fromstring(
        '<score-partwise><part-list><score-part id="P1"><part-name>Kit</part-name></score-part>'
        '</part-list><part id="P1"><measure number="1" width="200"><attributes>'
        "<divisions>4</divisions><time><beats>4</beats><beat-type>4</beat-type></time>"
        "<clef><sign>percussion</sign><line>2</line></clef></attributes>"
        f"{body}</measure></part></score-partwise>"))


def test_a_notehead_shape_crosses_over_only_where_both_engines_read_the_note():
    """The first engine has no x-notehead at all: 1,482 printed, 0 written."""
    first, second = _drums(None, None, None, None), _drums("x", None, "x", "x")
    assert two.copy_noteheads(first, second) == 3
    written = [n.findtext("notehead") for n in first.getroot().iter("note")]
    assert written == ["x", None, "x", "x"]
    tags = [c.tag for c in next(iter(first.getroot().iter("note")))]
    assert tags.index("notehead") == tags.index("stem") + 1


def test_an_inverted_triangle_from_the_second_engine_is_not_copied():
    """Audiveris writes `inverted triangle` where the page prints none: 79 and
    459 times in the held-out percussion caches, against 0 printed.  A triangle
    the page does print is written by `noteheads.as_printed`, which sees it and
    still has the second engine's triangles on that line as its witness."""
    first = _drums(None, None, None)
    second = _drums("x", "inverted triangle", "inverted triangle")
    assert two.copy_noteheads(first, second) == 1
    written = [n.findtext("notehead") for n in first.getroot().iter("note")]
    assert written == ["x", None, None]


def _box(cls, y0, y1, x=0):
    return {"cls": cls, "xyxy": [x, y0, x + 10, y1]}


def test_copisteria_systems_are_counted_from_the_barlines_level_with_each_clef():
    """It writes no system breaks, and without them the bar numbers a page
    prints cannot be used.  On a crooked percussion scan the barlines counted
    this way came to 96, the 96 bars it wrote."""
    from sheeets.recognize.engines import systems_from_detections

    found = [_box("clef_perc", 100, 140), _box("clef_perc", 300, 340),
             *[_box("barLine_single", 98, 142, x) for x in (30, 60, 90)],
             *[_box("rest_half", 110, 120, x) for x in (15, 45, 75)],
             *[_box("barLine_single", 298, 342, x) for x in (30, 60)],
             *[_box("note_quarter", 310, 320, x) for x in (15, 45)]]
    assert systems_from_detections(found) == [3, 2]


def test_a_barline_with_nothing_printed_before_it_does_not_close_a_bar():
    """A system that opens with a start-repeat: on a born-digital percussion
    part copisteria saw it twice, `barLine_single` at x=248 and
    `barLine_repeat_start` at 251, right after the clef (198-224) and before
    any music.  Counting both made 7 bars of a 5-bar system, the page's
    total 33 against 31 written, and no system could be marked, so none of
    its eight multi-bar rests got their printed length (2026-11-11)."""
    from sheeets.recognize.engines import systems_from_detections

    def at(cls, x0, x1):
        return {"cls": cls, "xyxy": [x0, 100, x1, 140]}

    found = [at("clef_perc", 198, 224),
             at("barLine_single", 248, 252), at("barLine_repeat_start", 251, 262),
             at("mRest_measure", 450, 480), at("barLine_single", 635, 639),
             at("mRest_measure", 846, 876), at("barLine_single", 1031, 1035),
             at("multiRest", 1121, 1400), at("barLine_double", 1460, 1466),
             at("mRest_measure", 1678, 1708), at("barLine_single", 1864, 1868),
             at("multiRest", 1934, 2200), at("barLine_final", 2291, 2300)]
    assert systems_from_detections(found) == [5]


def test_a_two_staff_part_counts_each_system_once_and_only_if_its_staves_agree():
    """A marimba on a grand staff: every system's barlines were counted on both
    staves, 50 for 20 bars, and no page of such a part was ever marked.  47 of
    175 percussion pages have two staves (2026-11-11)."""
    from sheeets.recognize.engines import systems_from_detections

    def system(y, bars):
        return [_box("clef_G2", y, y + 40), _box("clef_F4", y + 100, y + 140),
                *[_box("barLine_single", y - 2, y + 142, 30 * (i + 1)) for i in range(bars)],
                *[_box("note_quarter", y + 10, y + 20, 30 * i + 15) for i in range(bars)],
                *[_box("note_quarter", y + 110, y + 120, 30 * i + 15) for i in range(bars)]]

    found = system(100, 3) + system(400, 2)
    assert systems_from_detections(found, staves=2) == [3, 2]
    lopsided = [d for d in found if not (d["cls"] == "barLine_single" and d["xyxy"][1] > 390
                                         and d["xyxy"][0] == 60)]
    lopsided.append(_box("barLine_single", 498, 542, 60))  # seen on the lower staff only
    assert systems_from_detections(lopsided, staves=2) is None


def test_a_clef_after_music_on_its_line_is_a_change_of_clef_not_a_new_system():
    """A xylophone part changes to the bass clef in the middle of a line, and
    prints a courtesy clef at the end of the line before.  Each was taken for a
    system of its own: 39 bars as [4, 4, 4, 4, 4, 4, 0, 0, 4, 4, 4, 4], and the
    page refused.  Over 177 cached pages, the 26 clefs with music printed
    before them on their line *and* a barline to their left were all mid-line
    or end-of-line clefs (23 to 73 marks before each); no clef that opens a
    line had more than one mark before it, though 300 had a barline there
    (the line that joins a grand staff) (2026-11-11)."""
    from sheeets.recognize.engines import systems_from_detections

    found = [_box("clef_G2", 100, 140, 0), _box("clef_G2", 300, 340, 0),
             *[_box("barLine_single", 98, 142, x) for x in (30, 60, 90)],
             *[_box("note_quarter", 110, 120, x) for x in (15, 45, 75)],
             _box("clef_F4", 300, 330, 42),  # a change of clef after bar 1
             _box("clef_F4", 105, 125, 95),  # its courtesy clef, ending the line before
             *[_box("barLine_single", 298, 342, x) for x in (30, 60)],
             *[_box("note_quarter", 310, 320, x) for x in (15, 50)]]
    assert systems_from_detections(found) == [3, 2]


def test_an_end_repeat_touching_a_start_repeat_is_one_barline():
    """`:||:` is two detections, `barLine_repeat_end` and `barLine_repeat_start`,
    0 to 3 px apart (10 such pairs on 177 cached pages, never further).  A
    tuplet bracket's end above the staff between them, or a gap of 32 px from
    one left edge to the other, made each pair two bars: a drum-kit line of 3
    bars came out 4 (2026-11-11)."""
    from sheeets.recognize.engines import systems_from_detections

    def at(cls, x0, x1, y0=100, y1=140):
        return {"cls": cls, "xyxy": [x0, y0, x1, y1]}

    found = [at("clef_perc", 297, 327),
             at("note_quarter", 500, 520), at("barLine_single", 1004, 1015),
             at("note_quarter", 1300, 1320),
             at("barLine_repeat_end", 1654, 1684), at("barLine_repeat_start", 1686, 1719),
             at("note_quarter", 2000, 2020), at("barLine_single", 2426, 2436)]
    assert systems_from_detections(found) == [3]
    found.append(at("spanEnd_tr", 1685, 1700, 60, 90))  # a bracket ends between them
    assert systems_from_detections(found) == [3]


def _reading(*lines, staves=None, systems=None):
    """A copisteria `.reading.json`: one measure token per bar, in its order
    (system, staff, bar), the clef head read on the first bar of each line."""
    tokens, i = {}, 0
    for bars in lines:
        for bar in range(bars):
            tokens[str(i)] = {"cls": {"v": "measure"}, "clef": {"v": "perc" if bar == 0 else None}}
            tokens[str(i + 1)] = {"cls": {"v": "note_quarter"}}
            i += 2
    return {"tokens": tokens, "staves": len(lines) if staves is None else staves,
            "systems": len(lines) if systems is None else systems}


def test_copisteria_s_own_lines_are_the_systems_and_win_over_a_barline_count():
    """Copisteria writes, beside its MusicXML, a `.reading.json` whose measure
    tokens come in the order it writes the bars (system, staff, bar) and
    whose clef head is read on the first bar of every line.  Those lines are
    *its* systems, so they place the breaks in *its* bars, which a count of
    the page's barlines cannot: on a xylophone page it dropped an empty bar
    of the first line, and the barlines said [4, 4, ...] where its file has
    [3, 4, ...]; on a glockenspiel page it took a multi-bar rest's stroke for
    a barline in line 2 and lost a bar in line 5.  Measured on 177 cached
    pages (2026-11-11): the reading marks 163, the barline count 119; of the
    117 marked by the reading that Audiveris could check, 115 agree, and the
    other two were looked at bar by bar and are right for copisteria's file
    (Audiveris is right for the page, which is not what a break is for)."""
    from sheeets.recognize.engines import systems_from_reading

    assert systems_from_reading(_reading(3, 4, 1)) == [3, 4, 1]
    assert systems_from_reading(_reading(2, 2, 3, 3, systems=2), staves=2) == [2, 3]
    # a clef head read in the middle of a line makes one line too many
    assert systems_from_reading(_reading(3, 4, 1, staves=2, systems=2)) is None
    # the two staves of a system must hold the same number of bars
    assert systems_from_reading(_reading(2, 3, 3, 3, systems=2), staves=2) is None
    # its layout's count of systems must agree too
    assert systems_from_reading(_reading(2, 2, 3, 3, systems=1), staves=2) is None


def test_mark_systems_takes_copisteria_s_lines_where_it_wrote_them(tmp_path):
    import json

    from sheeets.recognize.engines import mark_systems

    xml = tmp_path / "page001.musicxml"
    page([BAR, BAR, BAR, BAR, BAR]).write(xml)
    # barlines that would say [3, 2]
    found = [_box("clef_perc", 100, 140), _box("clef_perc", 300, 340),
             *[_box("rest_half", 110, 120, x) for x in (15, 45, 75)],
             *[_box("note_quarter", 310, 320, x) for x in (15, 45)],
             *[_box("barLine_single", 98, 142, x) for x in (30, 60, 90)],
             *[_box("barLine_single", 298, 342, x) for x in (30, 60)]]
    (tmp_path / "page001.dets_v7_2048.json").write_text(json.dumps(found))
    (tmp_path / "page001.reading.json").write_text(json.dumps(_reading(2, 3)))
    assert mark_systems(xml)
    starts = [i for i, m in enumerate(ET.parse(xml).getroot().find("part").findall("measure"))
              if m.find("print") is not None and m.find("print").get("new-system") == "yes"]
    assert starts == [2]
    # where its reading cannot be used, the page is left alone, not counted
    fresh = tmp_path / "fresh" / "page001.musicxml"
    fresh.parent.mkdir()
    page([BAR, BAR, BAR, BAR, BAR]).write(fresh)
    (fresh.parent / "page001.reading.json").write_text(json.dumps(_reading(2, 3, staves=3)))
    assert not mark_systems(fresh, tmp_path / "page001.png")


def _line_end(tmp_path, *after):
    """Two lines of two bars, and `after` read behind the first one's last
    barline as a bar of its own; returns the file and its reading."""
    import json

    barline = {"cls": "barLine_single", "xyxy": [480, 100, 484, 140]}     # a space is 10
    boxes, tokens, bars = [], {}, 0

    def token(kind, box, **more):
        tokens[str(len(boxes))] = {"cls": {"v": kind}, **more}
        boxes.append({"cls": kind, "xyxy": box})

    for line, count in enumerate((3 if after else 2, 2)):
        for bar in range(count):
            token("measure", [0, 0, 0, 0], clef={"v": "perc" if not bar else None})
            bars += 1
            if bar == 2:
                for kind, box in after:
                    token(kind, box)
                continue
            token("note_quarter", [100 + 200 * bar, 110, 112 + 200 * bar, 120])
            token("barLine_single", barline["xyxy"] if bar else [280, 100, 284, 140])
    xml = tmp_path / "page001.musicxml"
    page([BAR] * bars).write(xml)
    (tmp_path / "page001.dets_v7_2048.json").write_text(json.dumps(boxes))
    (tmp_path / "page001.reading.json").write_text(json.dumps(
        {"tokens": tokens, "staves": 2, "systems": 2}))
    return xml


def test_a_time_signature_printed_as_a_warning_after_a_line_is_no_bar(tmp_path):
    """Its digits were read as whole notes over each other and given a bar; the
    line then held one bar more than the page, the counts of its rests went to
    the wrong bars and a bar with a note in it became a rest (2026-12-04)."""
    import json

    from sheeets.recognize.engines import mark_systems
    from sheeets.two_engines import warned_bars
    from sheeets.transcribe import PageRead

    digits = [("note_whole", [490, 100, 508, 119]), ("meterSig_6_8", [490, 121, 508, 140])]
    xml = _line_end(tmp_path, *digits)
    for _again in range(2):                # a cached page is marked on every run
        assert mark_systems(xml)
        assert len(ET.parse(xml).getroot().find("part").findall("measure")) == 4
        assert _breaks(xml) == [[2]]
    reading = json.loads((tmp_path / "page001.reading.json").read_text())
    assert reading["warned_bars"] == [2]
    (doubt,) = warned_bars([PageRead(page=1, first_measure=0, measures=4, parts=1)], tmp_path)
    assert doubt.resolved and doubt.page == 1


def test_a_faint_digit_whose_key_is_a_few_places_off_is_found_by_its_class(tmp_path):
    """A hand-set 6/8 came back as three whole notes; the faint third one's key
    pointed at a sign at the other end of the line, so the bar seemed a
    hundred spaces wide and stayed (two parts, 2027-01-01)."""
    import json

    from sheeets.recognize.engines import mark_systems

    xml = _line_end(tmp_path, ("note_whole", [490, 100, 508, 119]),
                    ("note_whole", [490, 121, 512, 140]))
    path, found = tmp_path / "page001.reading.json", tmp_path / "page001.dets_v7_2048.json"
    reading, boxes = json.loads(path.read_text()), json.loads(found.read_text())
    tokens = {}
    for key, token in reading["tokens"].items():
        tokens[key] = token
        if boxes[int(key)]["xyxy"] == [490, 121, 512, 140]:     # the faint one after it
            tokens[str(len(boxes))] = {"cls": {"v": "note_whole"}, "real": {"det": 0.131}}
    boxes += [{"cls": "artic_accent", "conf": 0.13, "xyxy": [100, 90, 110, 96]},
              {"cls": "note_whole", "conf": 0.131, "xyxy": [491, 104, 510, 118]}]
    path.write_text(json.dumps({**reading, "tokens": tokens}))
    found.write_text(json.dumps(boxes))
    assert mark_systems(xml)
    assert len(ET.parse(xml).getroot().find("part").findall("measure")) == 4


def test_a_last_bar_with_music_in_it_is_kept_whatever_closes_it(tmp_path):
    from sheeets.recognize.engines import mark_systems

    for k, after in enumerate((
            [("note_whole", [530, 100, 548, 110])],                      # stands out in its bar
            [("note_quarter", [490, 100, 502, 110])],
            [("note_whole", [490, 100, 508, 110]), ("note_whole", [540, 100, 558, 110])])):
        folder = tmp_path / str(k)
        folder.mkdir()
        xml = _line_end(folder, *after)
        mark_systems(xml)
        assert len(ET.parse(xml).getroot().find("part").findall("measure")) == 5


def _breaks(xml):
    """Per part, the measures (from 0) that open a new system."""
    return [[i for i, m in enumerate(part.findall("measure"))
             if m.find("print") is not None and m.find("print").get("new-system") == "yes"]
            for part in ET.parse(xml).getroot().findall("part")]


def test_a_score_of_several_parts_counts_every_staff_of_every_part_in_a_system(tmp_path):
    """A system of a score holds a staff of every part, and copisteria's
    reading has a line for each.  `mark_systems` took its staves from the
    file only when it had one part, so a duet was read as one staff per
    system, its lines never grouped, and every score was refused.  Measured
    on 792 cached readings (2026-11-11): 66 of the 113 refused pages had
    several parts, 14 of them the roundtrip's generated scores, and on all
    14 the lines copisteria's measure boxes wrap into are the lines its clef
    heads give.  A break opens the same bar in every part, because it is a
    break in the score."""
    import json

    from sheeets.recognize.engines import mark_systems

    xml = tmp_path / "page001.musicxml"
    page([BAR] * 5, [BAR] * 5).write(xml)
    (tmp_path / "page001.reading.json").write_text(json.dumps(_reading(2, 2, 3, 3, systems=2)))
    assert mark_systems(xml)
    assert _breaks(xml) == [[2], [2]]


def test_a_part_of_two_staves_beside_a_part_of_one_makes_systems_of_three(tmp_path):
    """A piano and a violin: three lines of copisteria's reading to a system,
    two of them the piano's.  And a two-staff part alone (a marimba) is still
    two lines to a system, as it was before several parts were counted."""
    import json

    from sheeets.recognize.engines import mark_systems

    xml = tmp_path / "page001.musicxml"
    tree = page([BAR] * 5, [BAR] * 5)
    attributes = tree.getroot().find("part").find("measure/attributes")
    staves = ET.Element("staves")
    staves.text = "2"
    attributes.insert(list(attributes).index(attributes.find("clef")), staves)
    tree.write(xml)
    (tmp_path / "page001.reading.json").write_text(
        json.dumps(_reading(2, 2, 2, 3, 3, 3, systems=2)))
    assert mark_systems(xml)
    assert _breaks(xml) == [[2], [2]]

    alone = tmp_path / "marimba" / "page001.musicxml"
    alone.parent.mkdir()
    page([BAR] * 5, staves=2).write(alone)
    (alone.parent / "page001.reading.json").write_text(json.dumps(_reading(3, 3, 2, 2, systems=2)))
    assert mark_systems(alone)
    assert _breaks(alone) == [[3]]


def test_a_staff_left_out_of_one_system_of_a_score_refuses_rather_than_misplaces(tmp_path):
    """A score's engraver may leave a part's staff out of a system where it
    rests, and copisteria's reading then has fewer lines in that system.
    Its lines carry no staff number, so nothing says which system lost one:
    grouped two at a time they would pair a staff of one system with a staff
    of the next.  The reading's own count of staves and systems is what
    refuses it -- a dropped staff makes the staves no multiple of the parts',
    and two dropped staves make one system too few."""
    import json

    from sheeets.recognize.engines import mark_systems

    for lines, staves, systems in [((2, 2, 3), 3, 2),            # one staff dropped
                                   ((2, 2, 3, 3, 2, 2), 6, 4),   # two systems lose one
                                   ((2, 3, 3, 3), 4, 2)]:        # staves that disagree
        folder = tmp_path / f"{len(lines)}-{systems}"
        folder.mkdir()
        xml = folder / "page001.musicxml"
        page([BAR] * sum(lines[::2]), [BAR] * sum(lines[::2])).write(xml)
        (folder / "page001.reading.json").write_text(
            json.dumps(_reading(*lines, staves=staves, systems=systems)))
        assert not mark_systems(xml)
        assert _breaks(xml) == [[], []]


def test_parts_of_different_lengths_are_never_marked(tmp_path):
    """A break is a bar of the score, so every part must have the bars the
    systems add up to; one part short by a bar and no part is marked."""
    import json

    from sheeets.recognize.engines import mark_systems

    xml = tmp_path / "page001.musicxml"
    page([BAR] * 5, [BAR] * 4).write(xml)
    (tmp_path / "page001.reading.json").write_text(json.dumps(_reading(2, 2, 3, 3, systems=2)))
    assert not mark_systems(xml)
    assert _breaks(xml) == [[], []]


def test_a_break_an_earlier_count_wrote_is_taken_out_when_the_count_changes(tmp_path):
    """A cached page is marked again on every run, and the breaks of the
    first run were left in beside the next run's: with the counting changed
    on 2026-11-11, a page marked [3, 2] and now [2, 3] would carry both."""
    import json

    from sheeets.recognize.engines import mark_systems

    xml = tmp_path / "page001.musicxml"
    page([BAR, BAR, BAR, BAR, BAR]).write(xml)
    tree = ET.parse(xml)
    ET.SubElement(tree.getroot().find("part").findall("measure")[3], "print",
                  {"new-system": "yes"})
    tree.write(xml)

    def starts():
        return [i for i, m in enumerate(ET.parse(xml).getroot().find("part").findall("measure"))
                if m.find("print") is not None and m.find("print").get("new-system") == "yes"]

    (tmp_path / "page001.reading.json").write_text(json.dumps(_reading(2, 3)))
    assert mark_systems(xml) and starts() == [2]
    (tmp_path / "page001.reading.json").write_text(json.dumps(_reading(2, 3, staves=3)))
    assert not mark_systems(xml) and starts() == []


def test_systems_are_written_only_when_the_barlines_account_for_every_bar(tmp_path):
    import json

    from sheeets.recognize.engines import mark_systems

    tree = page([BAR, BAR, BAR, BAR, BAR])
    xml = tmp_path / "page001.musicxml"
    tree.write(xml)
    found = [_box("clef_perc", 100, 140), _box("clef_perc", 300, 340),
             *[_box("rest_half", 110, 120, x) for x in (15, 45, 75)],
             *[_box("note_quarter", 310, 320, x) for x in (15, 45)],
             *[_box("barLine_single", 98, 142, x) for x in (30, 60, 90)],
             *[_box("barLine_single", 298, 342, x) for x in (30, 60)]]
    (tmp_path / "page001.dets_v7_2048.json").write_text(json.dumps(found))
    assert mark_systems(xml)
    starts = [i for i, m in enumerate(ET.parse(xml).getroot().find("part").findall("measure"))
              if m.find("print") is not None and m.find("print").get("new-system") == "yes"]
    assert starts == [3]
    (tmp_path / "page001.dets_v7_2048.json").write_text(json.dumps(found[:-1]))
    fresh = tmp_path / "fresh" / "page001.musicxml"
    fresh.parent.mkdir()
    page([BAR, BAR, BAR, BAR, BAR]).write(fresh)
    assert not mark_systems(fresh, tmp_path / "page001.png")


def test_a_bar_the_engines_differ_on_carries_its_printed_number(scan, tmp_path):
    """The review screen finds a bar by the number it prints; on a real crooked
    scan all 31 such doubts came back with none."""
    first = Canned({"page001": page([BAR, BAR, BAR])})
    second = Canned({"page001": page([BAR, BAR, other_bar()])})
    result = run(scan, tmp_path, first, second)
    listed = [d for d in result.doubts if d.kind == two.ENGINES_DIFFER]
    assert [(d.measure, d.number) for d in listed] == [(2, "3")]


def _reading_missing_heads(lines, missed=(), symbol=True, symbol_at=None):
    """A reading of a page whose lines hold `lines` bars in copisteria's file,
    with the clef head of each line in `missed` not read -- that line runs on
    from the line before, as on the straightened crooked scan.  Its clef is
    still a symbol token after the line's first measure (`symbol`), or after
    measure `symbol_at[i]` of the merged reading line where given."""
    tokens, i = {}, 0

    def add(token):
        nonlocal i
        tokens[str(i)] = token
        i += 1

    for number, bars in enumerate(lines):
        for bar in range(bars):
            head = bar == 0 and number not in missed
            add({"cls": {"v": "measure"}, "clef": {"v": "perc" if head else None}})
            if bar == 0 and symbol and (symbol_at is None or number not in symbol_at):
                add({"cls": {"v": "clef_perc"}})
            add({"cls": {"v": "note_quarter"}})
    if symbol_at:
        # move the clef symbol of a missed line to another measure of the run
        measures = [k for k, t in tokens.items() if t["cls"]["v"] == "measure"]
        out, moved = {}, {measures[at] for at in symbol_at.values()}
        for key, token in tokens.items():
            out[key] = token
            if key in moved:
                out[f"c{key}"] = {"cls": {"v": "clef_perc"}}
        tokens = out
    return {"tokens": tokens, "staves": len(lines), "systems": len(lines)}


def test_reading_lines_are_lined_up_with_detection_lines_where_a_clef_head_was_missed():
    """The crooked fleet scan, straightened (2026-11-11): copisteria's reading
    has 13 lines [9, 10, 11, 5, 5, 6, 7, 7, 8, 8, 7, 6, 6] = 95, the bars it
    wrote, though it says 14 systems; the clefs and barlines on the page give
    14 lines [9, 10, 7, 5, 5, 5, 6, 7, 7, 8, 8, 7, 6, 6] = 96.  Its third line
    is the page's third and fourth run together, one bar short (it dropped
    the fourth line's first bar, clef and all), and every other line is the
    page's own.  There is one way to line them up."""
    from sheeets.recognize.engines import line_up

    have = [9, 10, 11, 5, 5, 6, 7, 7, 8, 8, 7, 6, 6]
    shown = [9, 10, 7, 5, 5, 5, 6, 7, 7, 8, 8, 7, 6, 6]
    groups = line_up(have, shown)
    assert groups[:4] == [(0, 1), (1, 2), (2, 4), (4, 5)]
    assert groups[-1] == (13, 14)


def test_two_equally_good_ways_of_lining_the_lines_up_is_no_way():
    """A file line of 5 and one of 5 against page lines of 5, 1 and 5: the
    short line of one bar belongs to either, one bar over each way.  A break
    put in on a guess is a bar number and a rehearsal letter in the wrong
    place, so neither is chosen."""
    from sheeets.recognize.engines import line_up

    assert line_up([5, 5], [5, 1, 5]) is None
    assert line_up([5, 6], [5, 1, 5]) == [(0, 1), (1, 3)]
    # nothing lines up within a bar a line: the file lost far more than a head
    assert line_up([1, 3, 4], [8, 3, 9]) is None


def test_a_merged_line_is_split_where_copisteria_read_its_clef_and_the_counts_allow():
    """On the straightened crooked scan the clef of the page's fourth line is
    in the reading as a symbol token after the eighth measure of its merged
    third line, though no clef head was read there: split there, the lines
    are [7, 4], within the page's [7, 5] with the dropped bar on the fourth
    line -- which is where it was dropped (the line's measure boxes start at
    x=653, after the clef).  All 13 breaks go in, and the page's 14 systems
    can be matched to its printed bar numbers."""
    from sheeets.recognize.engines import systems_by_alignment

    file_lines = [9, 10, 7, 4, 5, 5, 6, 7, 7, 8, 8, 7, 6, 6]
    shown = [9, 10, 7, 5, 5, 5, 6, 7, 7, 8, 8, 7, 6, 6]
    reading = _reading_missing_heads(file_lines, missed={3})
    lined = systems_by_alignment(reading, shown, sum(file_lines))
    assert lined.counts == file_lines
    assert lined.unplaced == []


def test_a_merged_line_whose_split_is_not_witnessed_keeps_its_breaks_out_and_says_so():
    """Without the clef symbol the dropped bar could be on either side of the
    break (7 | 4 or 6 | 5), so it is not put in; the breaks either side of
    the merged line are, and the merged line is named."""
    from sheeets.recognize.engines import systems_by_alignment

    file_lines = [9, 10, 7, 4, 5]
    reading = _reading_missing_heads(file_lines, missed={3}, symbol=False)
    lined = systems_by_alignment(reading, [9, 10, 7, 5, 5], sum(file_lines))
    assert lined.counts == [9, 10, 11, 5]
    assert lined.unplaced == [2]


def test_a_merged_line_whose_counts_are_exact_is_split_where_the_page_breaks_it():
    """No bar lost, only the head: the page's lines say 7 | 5 and the file's
    merged line holds 12, so the break is after the seventh bar."""
    from sheeets.recognize.engines import systems_by_alignment

    reading = _reading_missing_heads([9, 7, 5], missed={2}, symbol=False)
    lined = systems_by_alignment(reading, [9, 7, 5], 21)
    assert (lined.counts, lined.unplaced) == ([9, 7, 5], [])


def test_a_clef_symbol_the_page_counts_deny_does_not_split_a_line():
    """A clef symbol in the middle of a line is also a change of clef (a
    xylophone part goes to the bass clef mid-line; the symbols alone split
    44 of 679 pages whose lines were right).  Where it would make the merged line
    [3, 8] against the page's [7, 5], the counts deny it, and the break is
    not put in -- not at the symbol and not at the count."""
    from sheeets.recognize.engines import systems_by_alignment

    reading = _reading_missing_heads([9, 7, 4], missed={2}, symbol_at={2: 12})
    lined = systems_by_alignment(reading, [9, 7, 5], 20)
    assert (lined.counts, lined.unplaced) == ([9, 11], [1])


def test_lining_up_is_refused_when_the_file_is_not_what_the_reading_counts():
    from sheeets.recognize.engines import systems_by_alignment

    reading = _reading_missing_heads([9, 7, 4], missed={2})
    assert systems_by_alignment(reading, [9, 7, 5], 21) is None
    # a line left whole on a page whose total is not short would be said by
    # nothing (the missing-bars doubt fires on a short page), so it is refused
    reading = _reading_missing_heads([10, 7, 4], missed={2}, symbol=False)
    assert systems_by_alignment(reading, [9, 7, 5], 21) is None


def test_mark_systems_lines_the_reading_up_with_the_barlines_when_neither_is_enough(tmp_path):
    """Where the reading has a line too few and the barlines a bar too many,
    each alone refuses and the page had no breaks at all; together they
    place the breaks they agree on."""
    import json

    from sheeets.recognize.engines import mark_systems

    xml = tmp_path / "page001.musicxml"
    page([BAR] * 6).write(xml)
    # barlines that say [2, 2, 3]: the last line has a bar the file has not
    found = [_box("clef_perc", 100, 140), _box("clef_perc", 300, 340), _box("clef_perc", 500, 540),
             *[_box("rest_half", 110, 120, x) for x in (15, 45)],
             *[_box("note_quarter", 310, 320, x) for x in (15, 45)],
             *[_box("note_quarter", 510, 520, x) for x in (15, 45, 75)],
             *[_box("barLine_single", 98, 142, x) for x in (30, 60)],
             *[_box("barLine_single", 298, 342, x) for x in (30, 60)],
             *[_box("barLine_single", 498, 542, x) for x in (30, 60, 90)]]
    (tmp_path / "page001.dets_v7_2048.json").write_text(json.dumps(found))
    (tmp_path / "page001.reading.json").write_text(
        json.dumps(_reading_missing_heads([2, 2, 2], missed={1})))
    assert mark_systems(xml)
    starts = [i for i, m in enumerate(ET.parse(xml).getroot().find("part").findall("measure"))
              if m.find("print") is not None and m.find("print").get("new-system") == "yes"]
    assert starts == [2, 4]


def test_copisteria_says_which_bar_each_multi_bar_rest_is_in():
    """Where a multi-bar rest sits is what lets its printed count be given to
    the right bar.  The page's own barline count puts note stems among the
    barlines (13 bars for a 5-bar system on a born-digital part), so the
    rests' places came out wrong too (2026-11-11)."""
    from sheeets.recognize.engines import bars_and_rests_from_detections

    def at(cls, x0, x1):
        return {"cls": cls, "xyxy": [x0, 100, x1, 140]}

    found = [at("clef_perc", 0, 20), at("note_half", 40, 50), at("barLine_single", 100, 103),
             at("multiRest", 120, 180), at("barLine_single", 200, 203),
             at("rest_quarter", 220, 230), at("barLine_single", 300, 303),
             at("multiRest", 320, 380), at("barLine_final", 400, 406)]
    assert bars_and_rests_from_detections(found) == [(4, [1, 3])]


def test_a_page_the_second_engine_could_not_read_is_one_doubt_not_one_per_bar(tmp_path):
    """Audiveris crashes on a born-digital part's first page (its tempo mark),
    and that page came back as 21 bar-by-bar disagreements, "the reading at
    audiveris has no bar here at all", which a reader takes for 21 things to
    check instead of one page nobody checked (2026-11-11)."""
    folder = tmp_path / "scan"
    folder.mkdir()
    for name in ("a.png", "b.png"):
        Image.fromarray(np.full((120, 90), 255, dtype="uint8")).save(folder / name)
    first = Canned({"page001": page([BAR, BAR, BAR]), "page002": page([BAR, BAR])})
    second = Canned({"page001": None, "page002": page([BAR, other_bar()])})
    result = run(folder, tmp_path, first, second)
    listed = [d for d in result.doubts if d.kind == two.ENGINES_DIFFER]
    assert [(d.page, d.measure) for d in listed if d.measure is None] == [(1, None)]
    assert "3" in [d for d in listed if d.measure is None][0].detail
    assert [d.measure for d in listed if d.measure is not None] == [4]
    assert result.compared == 2


# ------------------------------------------- what copisteria saw printed


def _sig(cls, x, y=100, height=40, width=20, conf=0.99):
    return {"cls": cls, "conf": conf, "xyxy": [x, y, x + width, y + height]}


def _line(y, *items):
    """One staff of detections: a clef at the left, then (class, x) pairs."""
    if not any(cls.startswith("clef_") for cls, _x in items):
        items = (("clef_perc", 10), *items)
    return [_sig(cls, x, y) for cls, x in items]


def _dets(folder, number, *lines):
    folder.mkdir(parents=True, exist_ok=True)
    found = [d for line in lines for d in line]
    (folder / f"page{number:03d}.dets_v7_1.json").write_text(json.dumps(found), encoding="utf-8")


def _time(beats, kind, hidden=False):
    shown = ' print-object="no"' if hidden else ""
    return (f"<attributes><time{shown}><beats>{beats}</beats>"
            f"<beat-type>{kind}</beat-type></time></attributes>")


def _key(fifths):
    return f"<attributes><key><fifths>{fifths}</fifths></key></attributes>"


def _spans(*counts):
    from sheeets.transcribe import PageRead
    out, at = [], 0
    for number, count in enumerate(counts, start=1):
        out.append(PageRead(page=number, first_measure=at, measures=count, parts=1))
        at += count
    return out


def test_a_time_signature_the_file_hides_and_the_page_never_prints_is_a_doubt(tmp_path):
    """Copisteria wrote `<time print-object="no">` 6/4 at two bars of a
    born-digital percussion part in 12/8, once mid-page and once at the head
    of page 2.  6/4 and 12/8 last the same, so no bar fails to add up, and
    Audiveris had crashed on that page; its own detections saw 12/8 and 6/8
    printed and nothing at either bar (2026-11-11)."""
    tree = page([BAR, BAR, _time(6, 4, hidden=True) + BAR], time=(12, 8))
    before = ET.tostring(tree.getroot())
    _dets(tmp_path, 1, _line(100, ("meterSig_12_8", 40), ("note_quarter", 100),
                             ("barLine_single", 150), ("note_quarter", 200)))
    found = two.printed_signature_doubts(tree, _spans(3), tmp_path)
    assert [(d.kind, d.page, d.measure) for d in found] == [(two.PRINTED, 1, 2)]
    assert found[0].suggestions == ["time signature 12/8"]
    assert ET.tostring(tree.getroot()) == before


def test_a_time_signature_read_as_another_is_a_doubt_with_what_the_page_prints(tmp_path):
    tree = page([BAR, _time(3, 4) + BAR, BAR])
    _dets(tmp_path, 1, _line(100, ("meterSig_4_4", 40), ("note_quarter", 100),
                             ("barLine_single", 150), ("meterSig_6_8", 170),
                             ("note_quarter", 220)))
    found = two.printed_signature_doubts(tree, _spans(3), tmp_path)
    assert [(d.measure, d.suggestions) for d in found] == [(1, ["time signature 6/8"])]


def test_a_courtesy_signature_at_the_end_of_a_line_is_not_a_change(tmp_path):
    """The signature printed after a line's last barline announces the next
    line.  On engraved vibraphone it was read at 0.40 as 1/4 where it said
    4/4, and taken for a change it made a doubt on every such line."""
    tree = page([BAR, BAR, _time(3, 4) + BAR])
    _dets(tmp_path, 1,
          _line(100, ("meterSig_4_4", 40), ("note_quarter", 100), ("barLine_single", 150),
                ("note_quarter", 200), ("barLine_single", 300), ("meterSig_1_4", 320)),
          _line(300, ("meterSig_3_4", 40), ("note_quarter", 100)))
    assert two.printed_signature_doubts(tree, _spans(3), tmp_path) == []


def test_a_key_signature_the_page_prints_differently_is_a_doubt(tmp_path):
    """Timpani, simulated photocopy: page 2 came back in C between two pages
    in three flats, each printing three flats on every line."""
    tree = page([BAR, BAR, _key(0) + BAR, _key(-3) + BAR], key=-3, clef=("F", 4))
    for number in (1, 2, 3):
        _dets(tmp_path, number, _line(100, ("clef_F4", 10), ("keySig_3f", 40),
                                      ("note_quarter", 100)))
    found = two.printed_signature_doubts(tree, _spans(2, 1, 1), tmp_path)
    assert [(d.page, d.part, d.staff, d.measure) for d in found] == [(2, "P1", 1, 2)]
    assert found[0].suggestions == ["key signature 3 flats"]


def test_a_line_with_no_key_read_is_not_a_change_to_c_when_the_next_line_disagrees(tmp_path):
    """A key signature missed on one line of vibraphone (all the others read
    one flat) is not a change to C for one line."""
    tree = page([BAR, BAR, BAR], key=-1)
    _dets(tmp_path, 1,
          _line(100, ("clef_G2", 10), ("keySig_1f", 40), ("note_quarter", 100)),
          _line(300, ("clef_G2", 10), ("note_quarter", 100)),
          _line(500, ("clef_G2", 10), ("keySig_1f", 40), ("note_quarter", 100)))
    assert two.printed_signature_doubts(tree, _spans(3), tmp_path) == []


def test_a_missed_key_on_the_last_line_of_a_page_is_not_a_change_to_c(tmp_path):
    """The line either side of a line with no key read can be on the next
    page.  On the roundtrip's band score (2026-11-11), once its systems were
    marked, the third part's last line of page 2 read no key signature where
    every line of every page prints three flats, and that line was taken for
    a change to C: the guard looked only at the lines of its own page."""
    tree = page([BAR, '<print new-system="yes"/>' + BAR, BAR], key=-3)
    _dets(tmp_path, 1,
          _line(100, ("clef_G2", 10), ("keySig_3f", 40), ("note_quarter", 100)),
          _line(300, ("clef_G2", 10), ("note_quarter", 100)))
    _dets(tmp_path, 2, _line(100, ("clef_G2", 10), ("keySig_3f", 40), ("note_quarter", 100)))
    assert two.printed_signature_doubts(tree, _spans(2, 1), tmp_path) == []


def test_two_engines_lists_a_time_signature_the_page_does_not_print(scan, tmp_path):
    _dets(tmp_path / "work" / "first" / "pages", 1,
          _line(100, ("meterSig_3_4", 40), ("note_quarter", 100)))
    first = Canned({"page001": page([BAR, BAR])})
    result = run(scan, tmp_path, first, Canned({"page001": page([BAR, BAR])}))
    listed = [d for d in result.doubts if d.kind == two.PRINTED]
    assert [(d.measure, d.number, d.suggestions) for d in listed] == \
        [(0, "1", ["time signature 3/4"])]
    assert "4/4" in listed[0].detail


def test_a_signature_check_that_breaks_costs_a_warning_not_the_reading(scan, tmp_path, monkeypatch):
    """The check only adds doubts; a detections file it cannot make sense of
    must not throw away a reading that may have taken an hour."""
    def broken(*args, **kwargs):
        raise ValueError("no such box")
    monkeypatch.setattr(two, "printed_signature_doubts", broken)
    result = run(scan, tmp_path, Canned({"page001": page([BAR, BAR])}),
                 Canned({"page001": page([BAR, BAR])}))
    assert Path(result.musicxml).exists()
    assert any("signature" in w and "no such box" in w for w in result.warnings)


# ------------------------------------------- which doubt to look at first


def _sure(*lines, staves=None, systems=None):
    """A copisteria `.reading.json` with a note per entry: each line is a list
    of bars, each bar a list of (class p, position p, onset p) for its notes."""
    tokens, i = {}, 0
    for bars in lines:
        for b, bar in enumerate(bars):
            tokens[str(i)] = {"cls": {"v": "measure", "p": 1.0},
                              "clef": {"v": "G2" if b == 0 else None}}
            i += 1
            for cls, pos, onset in bar:
                tokens[str(i)] = {"cls": {"v": "note_quarter", "p": cls}, "pos": {"v": 0, "p": pos},
                                  "dots": {"v": 0, "p": 1.0}, "onset": 0.0, "onset_p": onset}
                tokens[str(i + 1)] = {"cls": {"v": "barLine_single", "p": 0.01}}
                i += 2
    return {"tokens": tokens, "staves": len(lines) if staves is None else staves,
            "systems": len(lines) if systems is None else systems}


def test_the_first_engine_s_least_sure_decision_in_each_bar_is_read_from_its_reading():
    """The tokens of a bar are the ones written after its measure token; only
    notes and rests count (a barline's class at 0.01 is not the music's)."""
    reading = _sure([[(0.99, 0.6, 0.98), (0.97, 1.0, 1.0)], [], [(1.0, 1.0, 0.4)]],
                    [[(0.9, 1.0, 1.0)], [(1.0, 1.0, 1.0)], [(0.8, 1.0, 1.0)]], systems=1)
    assert two.bar_confidences(reading, staves=2) == {
        (0, 0): 0.6, (0, 1): None, (0, 2): 0.4, (1, 0): 0.9, (1, 1): 1.0, (1, 2): 0.8}
    # lines that do not make up its systems give nothing to go on
    assert two.bar_confidences(reading, staves=1) is None


def test_each_bar_the_engines_differ_on_carries_the_first_engine_s_confidence_in_it(tmp_path):
    """Measured on every engines-differ bar of 93 real piano systems (OLiMPiC)
    and of 72 engraved percussion readings, clean and simulated photocopy,
    against their answer keys (2026-11-11).  Within one file, ranking a
    wrong bar above a right one by copisteria's least sure decision in the
    bar (class, position, onset, dots): piano 0.785 (case bootstrap
    0.71-0.85), percussion clean 0.635 (0.60-0.72), photocopy 0.633
    (0.56-0.77).  Nothing computed from the two readings themselves -- adding
    up, how many notes differ, pitch or rhythm only, a run of differing bars --
    did so on both kinds of music."""
    import json

    tree = page([BAR, BAR, BAR, BAR])
    other = page([BAR, other_bar(), other_bar(), other_bar()])
    readings = tmp_path / "xml"
    readings.mkdir()
    (readings / "page001.reading.json").write_text(json.dumps(
        _sure([[(1.0, 1.0, 1.0)], [(0.99, 0.95, 1.0)], [(0.5, 1.0, 1.0)], []])))
    found, _compared, _agreed = two.compare_engines(tree, other, _spans(4), readings=readings)
    assert [(d.measure, d.confidence) for d in found] == [(1, 0.95), (2, 0.5), (3, None)]
    # without the reading nothing is guessed
    found, _c, _a = two.compare_engines(tree, other, _spans(4))
    assert [d.confidence for d in found] == [None, None, None]


def test_a_page_whose_reading_does_not_hold_its_bars_gives_no_confidence(tmp_path):
    """The reading is copisteria's page; the file may not be (a rest count put
    right adds measures).  A page whose reading holds another number of bars
    is not lined up bar by bar at a guess."""
    import json

    tree = page([BAR, BAR, BAR])
    other = page([BAR, other_bar(), other_bar()])
    readings = tmp_path / "xml"
    readings.mkdir()
    (readings / "page001.reading.json").write_text(json.dumps(
        _sure([[(1.0, 1.0, 1.0)], [(0.5, 1.0, 1.0)]])))
    found, _c, _a = two.compare_engines(tree, other, _spans(3), readings=readings)
    assert [d.confidence for d in found] == [None, None]


def test_the_doubts_to_look_at_first_are_the_ones_the_first_engine_was_least_sure_of():
    """An order, not a filter: every doubt is in it, those with no confidence
    after the others, in bar order.  Since 2026-11-13 it is one order over
    every kind (`review.order`; `tests/test_review.py` has the measurement):
    a doubt of another kind on a bar stands among the differing bars with no
    confidence, and one that names no bar after the bars."""
    from sheeets.transcribe import Doubt

    doubts = [Doubt(two.ENGINES_DIFFER, "a", measure=4, confidence=0.9),
              Doubt("metre", "b", measure=1),
              Doubt(two.ENGINES_DIFFER, "c", measure=7),
              Doubt(two.ENGINES_DIFFER, "d", measure=9, confidence=0.3),
              Doubt(two.ENGINES_DIFFER, "e", measure=2),
              Doubt(two.ENGINES_DIFFER, "f"),
              Doubt(two.ENGINES_DIFFER, "g", measure=5, confidence=0.3)]
    assert two.review_order(doubts) == [6, 3, 0, 1, 4, 2, 5]
    assert Doubt("metre", "b").confidence is None


class _CannedWithReading(Canned):
    """Copisteria writes `<page>.reading.json` beside each page it reads."""

    def __init__(self, pages, reading):
        super().__init__(pages)
        self.reading = reading

    def recognize_page(self, image, out_dir):
        import json

        path = super().recognize_page(image, out_dir)
        path.with_name(f"{path.stem}.reading.json").write_text(json.dumps(self.reading))
        return path


def test_a_reading_through_two_engines_carries_the_first_engine_s_confidence(scan, tmp_path):
    reading = _sure([[(1.0, 1.0, 1.0)], [(0.5, 1.0, 1.0)]])
    first = _CannedWithReading({"page001": page([BAR, BAR])}, reading)
    result = run(scan, tmp_path, first, Canned({"page001": page([BAR, other_bar()])}))
    listed = [d for d in result.doubts if d.kind == two.ENGINES_DIFFER]
    assert [(d.measure, d.confidence) for d in listed] == [(1, 0.5)]


# ------------------------------------------- bars the page does not print


def test_two_engines_lists_a_bar_cut_in_pieces_as_bars_to_merge(scan, tmp_path):
    first_half = note("C") + note("D") + '<note print-object="no"><rest/><duration>8</duration>' \
        '<voice>1</voice></note>'
    second_half = "<forward><duration>8</duration><voice>1</voice></forward>" + note("E") + note("F")
    first = Canned({"page001": page([BAR, first_half, second_half, BAR])})
    result = run(scan, tmp_path, first, Canned({"page001": page([BAR, BAR, BAR])}))
    listed = [d for d in result.doubts if d.kind == "split-bar"]
    assert [(d.measure, d.suggestions) for d in listed] == [(1, ["merge bars 2 to 3 into one bar"])]
    assert len(ET.parse(result.musicxml).getroot().find("part").findall("measure")) == 4


def test_a_check_for_extra_bars_that_breaks_costs_a_warning_not_the_reading(scan, tmp_path, monkeypatch):
    from sheeets import extra_bars

    def broken(*args, **kwargs):
        raise ValueError("no such bar")
    monkeypatch.setattr(extra_bars, "split_doubts", broken)
    result = run(scan, tmp_path, Canned({"page001": page([BAR, BAR])}),
                 Canned({"page001": page([BAR, BAR])}))
    assert Path(result.musicxml).exists()
    assert any("extra bars" in w and "no such bar" in w for w in result.warnings)


def test_a_page_with_a_multi_bar_rest_still_gets_its_confidences(tmp_path):
    """The file writes a rest of N bars as N measures; Copisteria's reading
    has the one bar the page prints.  Holy Night page 1 (31 printed bars, 49
    measures) gave every one of its 12 differing bars no confidence, so the
    review screen put them last in bar order (2026-11-11)."""
    import json

    from xml.etree import ElementTree as ET

    rest = '<note><rest measure="yes"/><duration>16</duration><voice>1</voice></note>'
    tree = page([BAR, rest, rest, BAR])
    tree.getroot().find("part").findall("measure")[1].insert(0, ET.fromstring(
        "<attributes><measure-style><multiple-rest>2</multiple-rest></measure-style></attributes>"))
    other = page([BAR, rest, rest, other_bar()])
    readings = tmp_path / "xml"
    readings.mkdir()
    (readings / "page001.reading.json").write_text(json.dumps(
        _sure([[(1.0, 1.0, 1.0)], [], [(0.5, 1.0, 1.0)]])))
    found, _compared, _agreed = two.compare_engines(tree, other, _spans(4), readings=readings)
    assert [(d.measure, d.confidence) for d in found] == [(3, 0.5)]


def test_the_first_engine_reads_the_page_turned_level(scan, tmp_path):
    """Copisteria does not deskew; a page tilted 1.1 deg read 0.023 of notes
    and 0.999 once turned flat (roundtrip small print, 2026-11-11)."""
    seen = []

    class Watching(Canned):
        def recognize_page(self, image, out_dir):
            seen.append(Path(image).name)
            return super().recognize_page(image, out_dir)

    run(scan, tmp_path, Watching({"page001": page([BAR, BAR])}), Canned({"page001": page([BAR, BAR])}))
    assert seen and all("deskew" in name for name in seen), seen


# ------------------------------------------- bars the file does not hold


class _CannedWithDetections(Canned):
    """Copisteria writes its detections beside each page image it reads."""

    def __init__(self, pages, dets):
        super().__init__(pages)
        self.dets = dets

    def recognize_page(self, image, out_dir):
        Path(image).with_name(f"{Path(image).stem}.dets_v7_2048.json").write_text(
            json.dumps(self.dets))
        return super().recognize_page(image, out_dir)


def test_two_engines_says_when_the_file_holds_fewer_bars_than_the_page_shows(scan, tmp_path):
    """The snare part: sixteen barlines on the page, one bar in the file, and
    Audiveris read nothing, so before this nothing said so (2026-11-11)."""
    from sheeets import missing_bars

    lines = [{"cls": "barLine_single", "conf": 0.99, "xyxy": [x, y, x + 9, y + 40]}
             for y in (100, 300, 500, 700) for x in (400, 800, 1200, 1600)]
    first = _CannedWithDetections({"page001": page([BAR])}, lines)
    result = run(scan, tmp_path, first, Canned({"page001": None}))
    listed = [d for d in result.doubts if d.kind == missing_bars.KIND]
    assert [(d.page, d.measure) for d in listed] == [(1, None)]
    assert len(ET.parse(result.musicxml).getroot().find("part").findall("measure")) == 1


def test_a_check_for_missing_bars_that_breaks_costs_a_warning_not_the_reading(scan, tmp_path, monkeypatch):
    from sheeets import missing_bars

    def broken(*args, **kwargs):
        raise ValueError("no such page")
    monkeypatch.setattr(missing_bars, "missing_bar_doubts", broken)
    result = run(scan, tmp_path, Canned({"page001": page([BAR, BAR])}),
                 Canned({"page001": page([BAR, BAR])}))
    assert Path(result.musicxml).exists()
    assert any("missing bars" in w and "no such page" in w for w in result.warnings)


# ------------------------------------------- lining the two readings up


_STEPS = "CDEFGAB"


def _tune(k):
    """A bar no other `_tune` bar shares a note with."""
    step, octave = _STEPS[k % 7], 3 + (k // 7) % 4
    return note(step, octave) + note(step, octave + 1) + note(_STEPS[(k + 2) % 7], octave) + note("B", 5)


def _rest(bars):
    """A rest of `bars` bars as MusicXML writes it: that many measures, the
    first saying how many."""
    head = (f"<attributes><measure-style><multiple-rest>{bars}</multiple-rest>"
            f"</measure-style></attributes>") if bars > 1 else ""
    return [head + note(duration=16, bar_rest=True)] + [note(duration=16, bar_rest=True)] * (bars - 1)


def _differ(tree, other):
    found, compared, agreed = two.compare_engines(tree, other, _spans(
        len(tree.getroot().find("part").findall("measure"))))
    return [d for d in found if d.kind == two.ENGINES_DIFFER], compared, agreed


def test_a_rest_the_engines_count_differently_is_one_doubt_at_the_rest():
    """MusicXML writes a rest of N bars as N measures.  Read as 4 by one engine
    and 3 by the other, the bars were lined up one by one and the measure
    left over, being empty, was a difference nobody listed: the two engines
    disagreeing about how long a rest is said nothing at all (2026-11-11)."""
    tree = page([_tune(0)] + _rest(4) + [_tune(1), _tune(2), _tune(3)])
    other = page([_tune(0)] + _rest(3) + [_tune(1), _tune(2), _tune(3)])
    listed, compared, agreed = _differ(tree, other)
    assert [d.measure for d in listed] == [1]
    assert "4" in listed[0].detail and "3" in listed[0].detail
    assert listed[0].suggestions == []      # one bar of a rest cannot be taken across
    assert (compared, agreed) == (8, 4)


def test_bars_after_a_rest_counted_differently_are_compared_with_each_other_even_when_the_totals_agree():
    """Two readings of one length were paired bar for bar whenever most of
    their notes matched that way, so a rest read as 2 bars by one engine and
    3 by the other, with a bar fewer later, put every bar between the two
    against its neighbour (three doubts, none of them true).  Paired straight
    across only where both have notes in the same bars, what is left is the
    rest and the bar one engine has and the other has not.  No such case was
    found in the cached benchmark readings (0 of 82 of equal length would
    pair differently); it is held here because it is silent when it
    happens."""
    body = [_tune(k) for k in range(25)]
    tree = page(body + _rest(2) + [_tune(30), _tune(31), _tune(32)])
    other = page(body + _rest(3) + [_tune(30), _tune(31)])
    listed, _c, _a = _differ(tree, other)
    assert [d.measure for d in listed] == [25, 29]
    assert "no bar here" in listed[1].detail


def test_a_rest_the_second_engine_reads_as_several_bars_where_the_file_has_one_is_said_at_that_bar():
    """The crooked scan: Copisteria wrote a printed 4-bar rest as one empty
    bar, Audiveris as a 4-bar rest, and the sidecar said only "the reading at
    audiveris found 7 more bar(s) on this page", at no bar (2026-11-11)."""
    tree = page([_tune(0), note(duration=16, bar_rest=True), _tune(1), _tune(2)])
    other = page([_tune(0)] + _rest(4) + [_tune(1), _tune(2)])
    listed, _c, _a = _differ(tree, other)
    assert [d.measure for d in listed] == [1]
    assert "4" in listed[0].detail


def test_bars_only_the_second_engine_read_are_one_doubt_at_the_bar_they_come_before():
    tree = page([_tune(0), _tune(1), _tune(4)])
    other = page([_tune(0), _tune(1), _tune(2), _tune(3), _tune(4)])
    listed, compared, agreed = _differ(tree, other)
    assert [d.measure for d in listed] == [2]
    assert "2 bar" in listed[0].detail
    assert (compared, agreed) == (3, 3)


def test_notes_in_a_bar_the_other_engine_reads_as_rest_are_still_listed():
    """Holy Night bar 31: a stray quarter in a printed whole-bar rest, the one
    bar of page 1 where Audiveris was right.  Lining rests up with rests must
    not lose the bar that has notes where the other engine has none."""
    tree = page([_tune(0), note("G", 4, duration=4), note(duration=16, bar_rest=True), _tune(1)])
    other = page([_tune(0)] + _rest(2) + [_tune(1)])
    listed, _c, _a = _differ(tree, other)
    assert 1 in [d.measure for d in listed]


def test_the_bar_offered_for_taking_is_the_one_the_comparison_paired_it_with():
    from sheeets import decisions

    body = [_tune(k) for k in range(25)]
    tree = page(body + _rest(2) + [_tune(30), _tune(31), _tune(32)])
    other = page(body + _rest(3) + [_tune(30), _tune(31)])
    index, _here, there = decisions.other_bar(tree, other, "P1", 27)
    assert index == 28
    assert decisions.other_bar(tree, other, "P1", 29) is None


def test_a_rest_that_ends_one_page_is_not_run_together_with_one_that_opens_the_next():
    """Holy Night: Audiveris could not read page 1, which ends in rests, and
    page 2 opens with a 3-bar rest both engines read.  Taken together, the
    file's rests at the end of page 1 and the start of page 2 were set
    against Audiveris's three, the doubt fell on the page nobody checked and
    was dropped, and page 2's rest counted as a disagreement: page 2 agreed
    on 17 of 24 bars where 20 is right.  A page is read on its own, so rests
    are not taken together across a page's start (2026-11-11)."""
    tree = page([_tune(0), note(duration=16, bar_rest=True), note(duration=16, bar_rest=True)]
                + _rest(2) + [_tune(1)])
    third = tree.getroot().find("part").findall("measure")[3]
    third.insert(0, ET.fromstring('<print new-page="yes"/>'))
    other = page(_rest(2) + [_tune(1)])
    found, compared, agreed = two.compare_engines(tree, other, _spans(3, 3), unread={1})
    assert [d.measure for d in found if d.kind == two.ENGINES_DIFFER and d.measure is not None] == []
    assert (compared, agreed) == (3, 3)


# ------------------------------------------- staves grouped differently page to page


def _two(scan, tmp_path, first, second):
    return two.read_with_two_engines(
        scan, tmp_path / "out.musicxml", first=first, second=second,
        readings=["plain"], workdir=tmp_path / "work", preview=False)


@pytest.fixture
def two_scans(tmp_path):
    folder = tmp_path / "scan2"
    folder.mkdir()
    for name in ("a.png", "b.png"):
        Image.fromarray(np.full((120, 90), 255, dtype="uint8")).save(folder / name)
    return folder


def test_a_file_whose_parts_change_page_to_page_where_the_second_engine_s_do_not_is_the_second_s(
        two_scans, tmp_path):
    """Measured on the bound score of 19 parts: copisteria found all 19 staves
    on each page and grouped them into systems of 2 to 6, so its pages held 5,
    13, 6 and 6 parts and the file 5 parts of 310 bars, where Audiveris read 19
    parts of 54 bars on every page.  The manuscript's one part came back as 2
    the same way, from one page."""
    first = Canned({"page001": page([BAR], [BAR]), "page002": page([BAR], time=None)})
    second = Canned({"page001": page([BAR]), "page002": page([BAR], time=None)})
    result = _two(two_scans, tmp_path, first, second)
    assert len(ET.parse(result.musicxml).getroot().findall("part")) == 1
    said = [d for d in result.doubts if d.kind == two.SECOND_WROTE]
    assert len(said) == 1 and "2, 1" in said[0].detail and "1 part" in said[0].detail
    assert result.engine.startswith(second.name) and "checked by" not in result.engine
    assert not [d for d in result.doubts if d.kind == two.ENGINES_DIFFER]
    report = json.loads(Path(result.report).read_text(encoding="utf-8"))
    assert any(d["kind"] == two.SECOND_WROTE for d in report["doubts"])


def test_a_file_whose_parts_hold_steady_stays_the_first_engine_s_even_against_a_different_count(
        two_scans, tmp_path):
    first = Canned({"page001": page([BAR], [BAR]), "page002": page([BAR], [BAR], time=None)})
    second = Canned({"page001": page([BAR]), "page002": page([BAR], time=None)})
    result = _two(two_scans, tmp_path, first, second)
    assert len(ET.parse(result.musicxml).getroot().findall("part")) == 2
    assert not [d for d in result.doubts if d.kind == two.SECOND_WROTE]


def test_the_second_engine_whose_own_pages_disagree_does_not_write_the_file(two_scans, tmp_path):
    first = Canned({"page001": page([BAR], [BAR]), "page002": page([BAR], time=None)})
    second = Canned({"page001": page([BAR], [BAR], [BAR]), "page002": page([BAR], time=None)})
    result = _two(two_scans, tmp_path, first, second)
    assert not [d for d in result.doubts if d.kind == two.SECOND_WROTE]


# ------------------------------------- the same notes, written differently


def _drum(step="C", octave=5, duration=4):
    return (f"<note><unpitched><display-step>{step}</display-step>"
            f"<display-octave>{octave}</display-octave></unpitched>"
            f"<duration>{duration}</duration><voice>1</voice></note>")


SNARE = note("C", 5) * 4          # as copisteria wrote it, under a treble clef
DRUMS = _drum() * 4               # as audiveris wrote it, under a percussion clef
PERCUSSION = ("percussion", 2)


def _written(found):
    return [d for d in found if d.kind == two.WRITTEN_DIFFERENTLY]


def test_notes_on_the_same_lines_written_as_pitches_by_one_engine_and_as_drums_by_the_other_are_said_once():
    """What was hoped to explain the real percussion lists, and does not.

    Classified on every bar the engines differ on (2026-11-12): of the four
    real percussion cases (drum kit 63 listed bars, photocopy 76, photograph
    64, crooked scan 38) **none** differs only in how it is written; both
    engines wrote unpitched notes under a percussion clef, or both wrote
    pitches.  On 43 engraved percussion pieces it is 3 bars of 555 listed
    (clean) and 2 of 634 (photocopy), all in kit-05, where copisteria read
    the first line's percussion clef as a treble clef and wrote pitches;
    copisteria was right against the key on all of them.  So the bars are
    not listed one by one, and the clef -- which is what the engines read
    differently -- is said once, at the first of them."""
    tree = page([SNARE, SNARE, SNARE])
    other = page([DRUMS, DRUMS, DRUMS], clef=PERCUSSION)
    found, compared, agreed = two.compare_engines(tree, other, _spans(3))
    assert not [d for d in found if d.kind == two.ENGINES_DIFFER]
    said = _written(found)
    assert [(d.measure, d.part, d.suggestions) for d in said] == [(0, "P1", [])]
    assert "3 bars" in said[0].detail and "clef" in said[0].detail
    assert "G2" in said[0].detail and "percussion" in said[0].detail
    assert (compared, agreed) == (3, 3)


def test_a_bar_that_differs_in_more_than_how_it_is_written_is_still_listed_as_a_difference():
    """kit-05's first line, clean: bars 1, 2 and 4 hold the same notes on the
    same lines, bar 3 does not (copisteria read one note a line higher), and
    bar 3 is one of the bars copisteria got wrong."""
    wrong = note("C", 5) * 3 + note("D", 5)
    tree = page([SNARE, SNARE, wrong, SNARE])
    other = page([DRUMS] * 4, clef=PERCUSSION)
    found, compared, agreed = two.compare_engines(tree, other, _spans(4))
    assert [d.measure for d in found if d.kind == two.ENGINES_DIFFER] == [2]
    said = _written(found)
    assert [d.measure for d in said] == [0] and "3 bars" in said[0].detail
    assert (compared, agreed) == (4, 3)


def test_each_page_says_for_itself_that_it_is_written_differently():
    """Each page is read on its own, and copisteria takes the clef per line:
    kit-02 has one such bar on one page and none on the others."""
    tree = page([SNARE, SNARE])
    tree.getroot().find("part").findall("measure")[1].insert(
        0, ET.fromstring('<print new-page="yes"/>'))
    other = page([DRUMS, DRUMS], clef=PERCUSSION)
    found, _compared, _agreed = two.compare_engines(tree, other, _spans(2))
    said = _written(found)
    assert [d.measure for d in said] == [0, 1]
    assert all("this bar" in d.detail for d in said)


def test_a_bar_written_as_drums_lines_up_with_the_same_bar_written_as_pitches():
    """kit-02, clean: copisteria wrote one bar as pitches; held against
    audiveris's unpitched bars it shared no note with any of them, and was
    paired with a bar six further on."""
    rest = '<note><rest measure="yes"/><duration>16</duration><voice>1</voice></note>'
    groove = note("C", 5) + note("C", 5) + note("F", 4, 8)
    drums = _drum() + _drum() + _drum("F", 4, 8)
    tree = page([rest, groove, SNARE, rest])
    other = page([rest, rest, drums, DRUMS, rest], clef=PERCUSSION)
    found, _compared, _agreed = two.compare_engines(tree, other, _spans(4))
    assert not [d for d in found if d.kind == two.ENGINES_DIFFER and "read twice" in d.detail]
    assert [d.measure for d in _written(found)] == [1]


def test_a_drum_note_is_not_the_same_line_as_a_pitch_under_a_bass_clef():
    """`<display-step>` is written as under a treble clef, so C5 unpitched is
    the third space and C5 under a bass clef is not on the staff."""
    tree = page([SNARE], clef=("F", 4))
    other = page([DRUMS], clef=PERCUSSION)
    found, _compared, agreed = two.compare_engines(tree, other, _spans(1))
    assert [d.measure for d in found if d.kind == two.ENGINES_DIFFER] == [0]
    assert not _written(found) and agreed == 0


def test_an_accidental_only_one_engine_read_is_a_difference_and_stays_listed():
    """Measured before leaving it alone: bars that differ only in accidentals
    are 33 of the listed bars on clean engraved percussion and copisteria is
    wrong against the key on 28 of them, 26 with no other doubt on the bar
    (photocopy 29, 24, 22; generated music 10 and 8, 13 and 10)."""
    tree = page([note("F", 4) + note("G", 4, 12)])
    other = page([note("F", 4, alter=1) + note("G", 4, 12)])
    found, _compared, agreed = two.compare_engines(tree, other, _spans(1))
    assert [d.measure for d in found if d.kind == two.ENGINES_DIFFER] == [0] and agreed == 0


def test_the_same_line_under_two_different_clefs_is_a_difference_and_stays_listed():
    """Two bars of a timpani piece, clean and photocopy: the engines put the
    notes on the same lines under different clefs, and copisteria was wrong
    against the key on both."""
    tree = page([note("C", 5) * 4])                       # third space, treble
    other = page([note("E", 3) * 4], clef=("F", 4))       # third space, bass
    found, _compared, agreed = two.compare_engines(tree, other, _spans(1))
    assert [d.measure for d in found if d.kind == two.ENGINES_DIFFER] == [0] and agreed == 0


def test_a_note_one_engine_holds_longer_is_a_difference_and_stays_listed():
    """Same notes at the same times with different lengths: 15 listed bars on
    clean engraved percussion, copisteria wrong on 6 (photocopy 23 and 7)."""
    tree = page([note("C", 5, 8) + note("C", 5, 8)])
    other = page([note("C", 5, 4) + note(rest=True) + note("C", 5, 8)])
    found, _compared, agreed = two.compare_engines(tree, other, _spans(1))
    assert [d.measure for d in found if d.kind == two.ENGINES_DIFFER] == [0] and agreed == 0


# ----------------------------------------------- a fuller bar is taken across


LACKS_ONE = note("C") + note("D") + note(rest=True) + note("F")   # adds up, E not read


class Thrice(Canned):
    """A second engine read three ways; each preparation may get its own page."""

    def recognize_page(self, image, out_dir):
        stem = Path(image).stem
        if stem not in self.pages:
            self.pages[stem] = self.pages[stem.split("-")[0]]
        return super().recognize_page(image, out_dir)


def run_thrice(scan, tmp_path, first, second):
    return two.read_with_two_engines(
        scan, tmp_path / "out.musicxml", first=first, second=second,
        readings=["plain", "large", "small"], workdir=tmp_path / "work", preview=False)


def _bars(result):
    return _bars_of(ET.parse(result.musicxml))


def _bars_of(tree):
    return [[e.pitch for e in bar.notes] for bar in notes.staves(tree)[0].bars]


def test_a_bar_the_second_engine_read_three_times_alike_with_every_note_of_the_first_and_more_is_taken(
        scan, tmp_path):
    """The one swap the answer keys support (2026-11-12).  Where audiveris's
    bar holds every note copisteria wrote and more, adds up, and is the same
    in all its readings, audiveris's bar was the better one in 157 of 158
    such bars and exactly right in 156: engraved percussion 56 of 57 clean
    (+81 notes of 18,319) and 58 of 58 photocopied (+70), generated music 21
    of 21 and 19 of 19, real piano systems 3 of 3.  The one worse: audiveris
    put a note of its own into a bar that was right."""
    first = Canned({"page001": page([BAR, LACKS_ONE])})
    second = Thrice({"page001": page([BAR, BAR])})
    result = run_thrice(scan, tmp_path, first, second)
    assert _bars(result) == [["C4", "D4", "E4", "F4"]] * 2


def test_a_taken_bar_is_listed_as_resolved_with_what_the_first_engine_read(scan, tmp_path):
    """A swap the benchmark supports is still a doubt, like the notehead copy:
    one in 158 was wrong, and a reader has to be able to see which bars."""
    first = Canned({"page001": page([BAR, LACKS_ONE])})
    second = Thrice({"page001": page([BAR, BAR])})
    result = run_thrice(scan, tmp_path, first, second)
    listed = [d for d in result.doubts if d.kind == two.ENGINES_DIFFER]
    assert [(d.measure, d.resolved) for d in listed] == [(1, "used the bar audiveris read")]
    assert "copisteria read C4@0+1 D4@1+1 F4@3+1" in listed[0].detail
    assert "E4@2+1" in listed[0].detail
    # nothing is offered for taking: the file already holds the other engine's bar
    assert listed[0].suggestions == []
    assert (1, 0) in result.flagged_bars() or (0, 1) in result.flagged_bars()


def test_a_fuller_bar_is_not_taken_when_the_second_engine_read_the_page_once(scan, tmp_path):
    """Without agreeing readings the same shape of bar is not worth taking:
    on real piano systems, every bar where audiveris only adds notes was
    better in 20 and worse in 13 of 33; with its readings agreeing and the
    bar adding up, 3 of 3."""
    first = Canned({"page001": page([BAR, LACKS_ONE])})
    second = Canned({"page001": page([BAR, BAR])})
    result = run(scan, tmp_path, first, second)
    assert _bars(result)[1] == ["C4", "D4", "F4"]
    assert [d.resolved for d in result.doubts if d.kind == two.ENGINES_DIFFER] == [""]


def test_a_fuller_bar_is_not_taken_when_the_second_engines_readings_differ_on_it(scan, tmp_path):
    other = note("C") + note("D") + note("G") + note("F")
    first = Canned({"page001": page([BAR, LACKS_ONE])})
    second = Thrice({"page001": page([BAR, BAR]), "page001-large": page([BAR, other])})
    result = run_thrice(scan, tmp_path, first, second)
    assert _bars(result)[1] == ["C4", "D4", "F4"]


def test_a_fuller_bar_that_does_not_add_up_is_not_taken():
    """On real piano, agreed readings that only add notes were better in 6
    and worse in 2 of 8; the 3 of them that add up were all better."""
    tree = page([LACKS_ONE])
    other = page([BAR + note("G")])
    doubts = []
    assert two.take_fuller_bars(tree, other, {("P1", 0)}, doubts) == 0
    assert len(notes.staves(tree)[0].bars[0].notes) == 3 and doubts == []


def test_notes_are_not_taken_into_a_bar_the_first_engine_left_empty():
    """The one such bar on the engraved percussion was a note audiveris made
    up in a bar of rest (a marimba part, bar 22)."""
    tree = page([note(bar_rest=True, duration=16)])
    other = page([BAR])
    assert two.take_fuller_bars(tree, other, {("P1", 0)}, []) == 0
    assert notes.staves(tree)[0].bars[0].notes == []


def test_a_bar_holding_a_note_the_second_engine_lacks_is_left_alone():
    """Any other difference stays a doubt and nothing more: taking every
    agreed, adding-up bar of audiveris's that differs lost 20 notes on the
    real piano systems (10 bars better, 8 worse)."""
    tree = page([note("C") + note("D") + note("A") + note(rest=True)])
    other = page([BAR])
    assert two.take_fuller_bars(tree, other, {("P1", 0)}, []) == 0
    assert [e.pitch for e in notes.staves(tree)[0].bars[0].notes] == ["C4", "D4", "A4"]


def test_a_fuller_bar_read_under_another_time_signature_is_not_taken():
    tree = page([note("C") + note("D") + note(rest=True)], time=(3, 4))
    other = page([BAR])
    assert two.take_fuller_bars(tree, other, {("P1", 0)}, []) == 0
    assert len(notes.staves(tree)[0].bars[0].notes) == 2


def test_a_fuller_bar_is_taken_only_if_every_staff_of_the_part_allows_it():
    """A measure goes across whole, so a piano's left hand must not lose a
    note for the right hand to gain one."""
    right = note("C", staff=1) + note("D", staff=1) + note(rest=True, staff=1) + note("F", staff=1)
    full = note("C", staff=1) + note("D", staff=1) + note("E", staff=1) + note("F", staff=1)
    back = "<backup><duration>16</duration></backup>"
    left = note("C", 3, 16, staff=2, voice=2)
    def piano(bar):
        from tests.test_notes import score
        return score([bar], attributes=(
            "<key><fifths>0</fifths></key><time><beats>4</beats><beat-type>4</beat-type></time>"
            "<staves>2</staves><clef number=\"1\"><sign>G</sign><line>2</line></clef>"
            "<clef number=\"2\"><sign>F</sign><line>4</line></clef>"))

    tree = piano(right + back + left)
    doubts = []
    lacking = piano(full + back + note(rest=True, duration=16, staff=2, voice=2))
    assert two.take_fuller_bars(tree, lacking, {("P1", 0)}, doubts) == 0
    whole = piano(full + back + left)
    assert two.take_fuller_bars(tree, whole, {("P1", 0)}, doubts) == 1
    assert [len(s.bars[0].notes) for s in notes.staves(tree)] == [4, 1]
    assert len(doubts) == 1 and doubts[0].resolved


def test_a_taken_bar_keeps_its_number_and_its_own_clef_and_time():
    tree = page([BAR, LACKS_ONE])
    other = page([BAR, BAR])
    assert two.take_fuller_bars(tree, other, {("P1", 0), ("P1", 1)}, []) == 1
    measures = tree.getroot().find("part").findall("measure")
    assert [m.get("number") for m in measures] == ["1", "2"]
    assert len(list(tree.getroot().iter("clef"))) == 1


def test_only_bars_every_returned_reading_agreed_on_count_as_settled(scan, tmp_path):
    from sheeets import transcribe as tr
    other = note("C") + note("D") + note("G") + note("F")
    second = Thrice({"page001": page([BAR, BAR, BAR]), "page001-small": page([BAR, other, BAR])})
    check = tr.transcribe(scan, tmp_path / "s.musicxml", engine=second, workdir=tmp_path / "w",
                          readings=["plain", "large", "small"], preview=False)
    assert two.settled_bars(check, ET.parse(check.musicxml)) == {("P1", 0), ("P1", 2)}
    once = tr.transcribe(scan, tmp_path / "o.musicxml", engine=second, workdir=tmp_path / "w1",
                         readings=["plain"], preview=False)
    assert two.settled_bars(once, ET.parse(once.musicxml)) == set()


def test_a_staff_neither_engine_wrote_on_needs_no_clef_for_the_bar_to_be_taken():
    """One of the three real piano bars the rule was measured on: audiveris
    stated no clef for a left hand that rests in both readings."""
    from tests.test_notes import score

    def piano(bar, clefs):
        return score([bar], attributes=(
            "<time><beats>4</beats><beat-type>4</beat-type></time><staves>2</staves>" + clefs))

    g = '<clef number="1"><sign>G</sign><line>2</line></clef>'
    f = '<clef number="2"><sign>F</sign><line>4</line></clef>'
    full = "".join(note(step, staff=1) for step in "CDEF")
    tree = piano(note("C", staff=1) + note("D", staff=1) + note(rest=True, staff=1)
                 + note("F", staff=1), g + f)
    assert two.take_fuller_bars(tree, piano(full, g), {("P1", 0)}, []) == 1
    assert len(notes.staves(tree)[0].bars[0].notes) == 4


def _sub(parent, xml, at=None):
    child = ET.fromstring(xml)
    parent.insert(len(parent) if at is None else at, child)
    return child


def test_a_taken_bar_brings_none_of_the_second_engines_words_or_lyrics():
    """Seen on the first piece looked at (a timpani part, bar 2): the bar
    taken from audiveris carried the piece's title as a direction and "All"
    as a lyric under a drum note.  Its text is the thing it reads worst; what
    crosses over is the notes."""
    tree, other = page([LACKS_ONE]), page([BAR])
    measure = other.getroot().find("part/measure")
    _sub(measure.findall("note")[0], "<lyric><syllabic>single</syllabic><text>All</text></lyric>")
    _sub(measure, "<direction><direction-type><words>Cubasonic</words></direction-type></direction>", 2)
    _sub(measure, "<harmony><root><root-step>C</root-step></root><kind>major</kind></harmony>", 2)
    assert two.take_fuller_bars(tree, other, {("P1", 0)}, []) == 1
    taken = tree.getroot().find("part/measure")
    assert len(taken.findall("note")) == 4
    assert not list(taken.iter("lyric")) and not list(taken.iter("words"))
    assert taken.find("harmony") is None


def test_a_taken_bar_keeps_what_the_first_engine_wrote_beside_its_notes():
    """Dynamics, words, lyrics, ties, slurs and repeat signs are not what
    the rule was measured on, so they stay the first engine's: a direction
    at the time it stood at, a lyric and a tie on the note they were on."""
    tree, other = page([LACKS_ONE, BAR]), page([BAR, BAR])
    old = tree.getroot().find("part/measure")
    first, _second, _rest, last = old.findall("note")
    _sub(first, "<lyric><syllabic>single</syllabic><text>Stil</text></lyric>")
    _sub(last, '<tie type="start"/>', 2)
    _sub(last, '<notations><tied type="start"/><slur type="stop" number="1"/></notations>')
    _sub(old, "<direction><direction-type><dynamics><f/></dynamics></direction-type></direction>",
         list(old).index(last))
    _sub(old, '<barline location="right"><repeat direction="backward"/></barline>')
    theirs = other.getroot().find("part/measure")
    _sub(theirs.findall("note")[3], '<notations><slur type="start" number="1"/></notations>')
    _sub(theirs, '<barline location="right"><bar-style>light-heavy</bar-style></barline>')
    assert two.take_fuller_bars(tree, other, {("P1", 0), ("P1", 1)}, []) == 1
    taken = tree.getroot().find("part/measure")
    notes_now = taken.findall("note")
    assert [n.findtext("pitch/step") for n in notes_now] == ["C", "D", "E", "F"]
    assert notes_now[0].findtext("lyric/text") == "Stil"
    assert notes_now[3].find("tie").get("type") == "start"
    assert [c.tag for c in notes_now[3].find("notations")] == ["tied", "slur"]
    assert notes_now[3].find("notations/slur").get("type") == "stop"
    direction = taken.find("direction")
    assert direction.find("direction-type/dynamics/f") is not None
    assert direction.findtext("offset") == "12"          # three quarters in, at 4 to the quarter
    assert taken.find("barline/repeat").get("direction") == "backward"
    assert len(taken.findall("barline")) == 1
    # and the file still reads as the same four notes, the tie with them
    bar = notes.staves(tree)[0].bars[0]
    assert [e.pitch for e in bar.notes] == ["C4", "D4", "E4", "F4"] and bar.notes[3].tied


def test_a_note_only_the_second_engine_read_brings_no_tie_or_slur_that_could_end_nowhere():
    tree, other = page([LACKS_ONE]), page([BAR])
    added = other.getroot().find("part/measure").findall("note")[2]
    _sub(added, '<tie type="start"/>', 2)
    _sub(added, '<notations><tied type="start"/><slur type="start"/><articulations><staccato/>'
                '</articulations></notations>')
    assert two.take_fuller_bars(tree, other, {("P1", 0)}, []) == 1
    note_e = tree.getroot().find("part/measure").findall("note")[2]
    assert note_e.find("tie") is None
    assert [c.tag for c in note_e.find("notations")] == ["articulations"]


def test_a_page_only_one_reading_came_back_for_has_no_settled_bar(scan, tmp_path):
    """Audiveris can crash on one preparation of a page and read the others;
    with two of three gone, the one left agreeing with itself is not
    agreement, and no bar of that page is taken."""
    from sheeets import transcribe as tr
    second = Thrice({"page001": page([BAR, BAR]), "page001-large": None, "page001-small": None})
    check = tr.transcribe(scan, tmp_path / "s.musicxml", engine=second, workdir=tmp_path / "w",
                          readings=["plain", "large", "small"], preview=False)
    assert two.settled_bars(check, ET.parse(check.musicxml)) == set()
    two_left = Thrice({"page001": page([BAR, BAR]), "page001-small": None})
    check = tr.transcribe(scan, tmp_path / "t.musicxml", engine=two_left, workdir=tmp_path / "w2",
                          readings=["plain", "large", "small"], preview=False)
    assert two.settled_bars(check, ET.parse(check.musicxml)) == {("P1", 0), ("P1", 1)}


# ------------------------------ the first engine's own second reading


def test_a_bar_the_first_engine_read_differently_a_second_time_is_looked_at_first():
    """Measured against the keys on 2026-11-12: Copisteria read again with its
    small detector (`--detector 2m`) differs from its first reading in 3 to
    4 % of generated bars and a quarter of engraved percussion bars.  Among
    the bars the engines differ on, putting those first and then the least
    confident ranks a wrong bar above a right one 0.83 / 0.77 of the time on
    generated music (clean / photocopy) where confidence alone gives 0.57 /
    0.38, and 0.73 / 0.78 against 0.63 / 0.61 on 28 percussion pieces.  On
    the files as written, among the bars still open: 346 on the photocopied
    percussion, the second reading differing on 165 of which 128 are wrong,
    against 56 wrong of the 181 it agrees on."""
    from sheeets.transcribe import Doubt

    doubts = [Doubt(two.ENGINES_DIFFER, "a", measure=4, confidence=0.2),
              Doubt(two.ENGINES_DIFFER, "b", measure=6, confidence=0.9, reread_differs=True),
              Doubt(two.ENGINES_DIFFER, "c", measure=7, reread_differs=False),
              Doubt(two.ENGINES_DIFFER, "d", measure=2, confidence=0.5, reread_differs=True),
              Doubt(two.ENGINES_DIFFER, "e", measure=1, reread_differs=True),
              # a bar already taken from that second reading is not one to look at first
              Doubt(two.ENGINES_DIFFER, "f", measure=3, confidence=0.6, reread_differs=True,
                    resolved=two.TOOK_AGAIN)]
    assert two.review_order(doubts) == [3, 1, 4, 0, 2, 5]


def test_each_bar_the_engines_differ_on_says_whether_the_first_engine_s_second_reading_differs():
    """Only the doubts are marked: no note is taken from the second reading,
    and a bar the engines agree on is not listed because it differs (of the
    bars only the second reading pointed at, 0 of 29 were wrong on generated
    music and 10 of 207 on percussion)."""
    from sheeets.transcribe import Doubt

    tree, again = page([BAR, BAR, BAR]), page([BAR, other_bar(), BAR])
    doubts = [Doubt(two.ENGINES_DIFFER, "x", part="P1", measure=1),
              Doubt(two.ENGINES_DIFFER, "y", part="P1", measure=2),
              Doubt("metre", "z", part="P1", measure=1),
              Doubt(two.ENGINES_DIFFER, "no bar")]
    before = ET.tostring(tree.getroot())
    assert two.second_reading_marks(tree, again, doubts) == (1, 2)
    assert [d.reread_differs for d in doubts] == [True, False, None, None]
    assert "read this bar differently" in doubts[0].detail and doubts[1].detail == "y"
    assert ET.tostring(tree.getroot()) == before and len(doubts) == 4


def test_a_second_reading_with_other_staves_marks_nothing():
    from sheeets.transcribe import Doubt

    doubts = [Doubt(two.ENGINES_DIFFER, "x", part="P1", measure=0)]
    assert two.second_reading_marks(page([BAR]), page([BAR], [BAR]), doubts) == (0, 0)
    assert doubts[0].reread_differs is None


class _CannedTwice(Canned):
    """An engine with another way of reading, as Copisteria has its small detector."""

    def __init__(self, pages, again):
        super().__init__(pages)
        self.again = Canned(again)

    def second_opinion(self):
        return self.again


def test_the_first_engine_reads_again_and_its_differing_bars_are_marked(scan, tmp_path):
    first = _CannedTwice({"page001": page([BAR, BAR, BAR])},
                         {"page001": page([BAR, BAR, other_bar()])})
    second = Canned({"page001": page([BAR, other_bar(), note("C") + note("D") + note("E") + note("A")])})
    result = run(scan, tmp_path, first, second)
    listed = [d for d in result.doubts if d.kind == two.ENGINES_DIFFER]
    assert [(d.measure, d.reread_differs) for d in listed] == [(1, False), (2, True)]
    assert _bars(result)[2] == ["C4", "D4", "E4", "F4"]          # the first reading stays
    assert [d["reread_differs"] for d in json.loads(Path(result.report).read_text())["doubts"]
            if d["kind"] == two.ENGINES_DIFFER] == [False, True]


def test_the_first_engine_is_not_read_again_when_the_engines_differ_nowhere(scan, tmp_path):
    first = _CannedTwice({"page001": page([BAR, BAR])}, {"page001": page([BAR, other_bar()])})
    result = run(scan, tmp_path, first, Canned({"page001": page([BAR, BAR])}))
    assert first.again.calls == []
    assert not [d for d in result.doubts if d.kind == two.ENGINES_DIFFER]


def test_a_second_reading_that_fails_costs_a_warning_not_the_reading(scan, tmp_path):
    first = _CannedTwice({"page001": page([BAR, BAR])}, {"page001": None})
    result = run(scan, tmp_path, first, Canned({"page001": page([BAR, other_bar()])}))
    listed = [d for d in result.doubts if d.kind == two.ENGINES_DIFFER]
    assert [(d.measure, d.reread_differs) for d in listed] == [(1, None)]
    assert any("read again" in w for w in result.warnings)


def _twice(main, again, second):
    return (_CannedTwice({"page001": main}, {"page001": again}), Canned({"page001": second}))


def test_the_first_engine_s_second_reading_of_a_bar_is_taken_where_the_second_engine_read_exactly_that(
        scan, tmp_path):
    """Two readings by one engine and a second engine agreeing with one of
    them is three witnesses.  Measured against the keys on 2026-11-12 with
    Copisteria's small detector as the second reading, offline and before any
    other rule: the bar was the better one in 43 of 43 on sixteen generated
    cases (clean and photocopy) and in 100 of 103 on 28 engraved percussion
    pieces.  As run, after `take_fuller_bars`: 18 bars on generated music, all
    then exactly right, 36 on percussion, 35 better, and 6 on 100 real piano
    systems, each a note better."""
    first, second = _twice(page([BAR, BAR]), page([BAR, other_bar()]), page([BAR, other_bar()]))
    result = run(scan, tmp_path, first, second)
    assert _bars(result) == [["C4", "D4", "E4", "F4"], ["C4", "D4", "E4", "G4"]]
    listed = [d for d in result.doubts if d.kind == two.ENGINES_DIFFER]
    assert [(d.measure, d.resolved, d.suggestions, d.reread_differs) for d in listed] == [
        (1, two.TOOK_AGAIN, [], True)]
    assert "F4" in listed[0].detail        # what the first reading held is still said


def test_a_second_reading_that_drops_a_note_is_not_taken_though_the_second_engine_drops_it_too(
        scan, tmp_path):
    """Two of the three bars of 146 that came out worse without this rule
    are one kit bar, clean and photocopied: three whole notes whose cymbal the
    small detector and Audiveris both missed.  Two engines missing the same
    hard sign is the common mistake; agreeing on a note that is there is not."""
    fewer = note("C") + note("D") + note("E", duration=8)
    first, second = _twice(page([BAR, BAR]), page([BAR, fewer]), page([BAR, fewer]))
    result = run(scan, tmp_path, first, second)
    assert _bars(result)[1] == ["C4", "D4", "E4", "F4"]
    listed = [d for d in result.doubts if d.kind == two.ENGINES_DIFFER]
    assert [(d.measure, d.resolved, d.reread_differs) for d in listed] == [(1, "", True)]


def test_a_second_reading_the_second_engine_does_not_match_note_for_note_is_not_taken():
    again = page([BAR, other_bar()])
    nearly = page([BAR, note("C") + note("D") + note("E") + note("G", duration=2) + note("A", duration=2)])
    tree = page([BAR, BAR])
    assert two.take_second_readings(tree, again, nearly, []) == 0
    assert [e.pitch for e in notes.staves(tree)[0].bars[1].notes] == ["C4", "D4", "E4", "F4"]


def test_a_second_reading_under_another_time_signature_is_not_taken():
    tree, again = page([BAR, BAR]), page([BAR, other_bar()], time=(2, 2))
    assert two.take_second_readings(tree, again, page([BAR, other_bar()]), []) == 0


def test_a_second_reading_is_taken_only_if_every_staff_it_changes_is_the_second_engine_s():
    def both(upper, lower):
        return page([upper + "<backup><duration>16</duration></backup>" + lower], staves=2)

    def low(*steps):
        return "".join(note(step, octave=3, staff=2) for step in steps)

    high = "".join(note(step, staff=1) for step in "CDEF")
    other_high = "".join(note(step, staff=1) for step in "CDEG")
    tree = both(high, low("C", "D", "E", "F"))
    again = both(other_high, low("C", "D", "E", "G"))
    assert two.take_second_readings(tree, again, both(other_high, low("C", "D", "E", "A")), []) == 0
    doubts = []
    assert two.take_second_readings(tree, again, both(other_high, low("C", "D", "E", "G")), doubts) == 1
    assert [[e.pitch for e in s.bars[0].notes][-1] for s in notes.staves(tree)] == ["G4", "G3"]
    assert [(d.kind, d.part, d.measure, d.resolved) for d in doubts] == [
        (two.ENGINES_DIFFER, "P1", 0, two.TOOK_AGAIN)]


# ------------------------------- a dropped bar is put in from the second engine


def _dropped(tmp_path):
    """A page of two lines, four bars and two, as copisteria's detector boxes
    them; its file with the third bar of the first line missing; and the
    second engine's file with it."""
    from tests.test_missing_bars import _staff

    folder = tmp_path / "work" / "first" / "pages"
    folder.mkdir(parents=True)
    (folder / "page001.dets_v7_1.json").write_text(json.dumps(
        _staff(100, (400, 800, 1200, 1600)) + _staff(300, (400, 800))), encoding="utf-8")
    low = note("G", 3) + note("A", 3) + note("B", 3) + note("C")
    new = '<print new-system="yes"/>'
    return (Canned({"page001": page([BAR, other_bar(), BAR, new + other_bar(), BAR])}),
            Thrice({"page001": page([BAR, other_bar(), low, BAR, new + other_bar(), BAR])}))


def test_two_engines_puts_in_a_bar_the_page_shows_and_the_second_engine_read(scan, tmp_path):
    """`dropped_bars` has the counts: 47 runs of bars on the engraved sets,
    every one the bar the key has there.  The bar is listed, resolved, and
    the page's span and the measure count grow with it."""
    first, second = _dropped(tmp_path)
    result = run_thrice(scan, tmp_path, first, second)
    assert _bars(result)[2] == ["G3", "A3", "B3", "C4"]
    assert result.measures == 6 and result.pages[0].measures == 6
    tree = ET.parse(result.musicxml)
    assert [m.get("number") for m in tree.getroot().iter("measure")] == list("123456")
    listed = [d for d in result.doubts if d.kind == "bar-put-in"]
    assert [(d.measure, d.number, bool(d.resolved)) for d in listed] == [(2, "3", True)]
    assert (0, 2) in result.flagged_bars()
    missing = [d for d in result.doubts if d.kind == "missing-bars"]
    assert missing and all("put in from audiveris" in d.detail for d in missing)


def test_a_bar_is_not_put_in_on_one_reading_of_the_second_engine(scan, tmp_path):
    first, second = _dropped(tmp_path)
    result = run(scan, tmp_path, first, second)
    assert result.measures == 5
    assert not [d for d in result.doubts if d.kind == "bar-put-in"]


# ---------------------------- a rhythm both of the first engine's readings doubt


def _rhythm(*lengths):
    """C D E F with these lengths, in sixteenths."""
    return "".join(note(step, duration=length) for step, length in zip("CDEF", lengths))


SWUNG = _rhythm(2, 6, 4, 4)       # adds up; the first engine's reading
OTHER_WAY = _rhythm(6, 2, 4, 4)   # adds up; its second reading


def test_a_rhythm_the_second_engine_read_alike_is_taken_where_the_first_engine_read_two():
    """The same pitches in the same number, another rhythm; Audiveris's bar
    adds up and its readings agree, under the same clef, key and time; and
    Copisteria's own second reading read the bar differently from its first.
    Against the keys on 43 engraved percussion pieces (2026-11-13), with the
    bars of the next test but one: 23 taken clean and 18 photocopied, all 41
    better, 39 then exactly right, 151 notes.  The situation did not arise
    on the generated cases, the repeat-sign cases, the 100 real piano systems
    or the eight fleet cases."""
    tree, other, again = page([BAR, SWUNG]), page([BAR, BAR]), page([BAR, OTHER_WAY])
    doubts = []
    assert two.take_agreed_rhythms(tree, other, {("P1", 0), ("P1", 1)}, again, doubts) == 1
    bar = notes.staves(tree)[0].bars[1]
    assert [(e.pitch, e.onset) for e in bar.notes] == [("C4", 0), ("D4", 1), ("E4", 2), ("F4", 3)]
    assert [(d.kind, d.measure, d.resolved) for d in doubts] == [(two.ENGINES_DIFFER, 1, two.TOOK)]
    assert "rhythm" in doubts[0].detail and "C4@0+0.5" in doubts[0].detail
    assert doubts[0].suggestions == []


def test_a_rhythm_is_not_taken_where_the_first_engine_read_the_bar_the_same_twice():
    """Without that, on the photocopied pieces: 8 better and 5 worse."""
    tree, other, again = page([BAR, SWUNG]), page([BAR, BAR]), page([BAR, SWUNG])
    assert two.take_agreed_rhythms(tree, other, {("P1", 0), ("P1", 1)}, again, []) == 0
    assert two.take_agreed_rhythms(tree, other, {("P1", 0), ("P1", 1)}, None, []) == 0


def test_a_rhythm_is_taken_where_the_first_engine_s_bar_does_not_add_up():
    """Nine such bars on those pieces, counted before the rule was written,
    with or without a second reading that differs: all nine better (86
    notes; one wrong length early in a bar puts every note after it in the
    wrong place)."""
    tree, other = page([BAR, _rhythm(2, 4, 4, 4)]), page([BAR, BAR])
    doubts = [two.Doubt("bar-length", "short", part="P1", measure=1)]
    assert two.take_agreed_rhythms(tree, other, {("P1", 0), ("P1", 1)}, None, doubts) == 1
    assert all(d.resolved for d in doubts)


def test_a_rhythm_is_not_taken_with_another_pitch_in_it():
    """Pitches are not Audiveris's to give: where only the pitches differ it
    was the worse engine on percussion (1 better, 21 worse) and on piano."""
    tree, again = page([BAR, SWUNG]), page([BAR, OTHER_WAY])
    other = page([BAR, note("C") + note("D") + note("E") + note("G")])
    assert two.take_agreed_rhythms(tree, other, {("P1", 0), ("P1", 1)}, again, []) == 0


def test_a_rhythm_is_not_taken_unless_the_second_engine_s_bar_is_settled_and_adds_up():
    tree, again = page([BAR, SWUNG]), page([BAR, OTHER_WAY])
    assert two.take_agreed_rhythms(tree, page([BAR, BAR]), {("P1", 0)}, again, []) == 0
    long = _rhythm(4, 4, 4, 8)
    assert two.take_agreed_rhythms(tree, page([BAR, long]), {("P1", 0), ("P1", 1)}, again, []) == 0


def test_a_rhythm_is_not_taken_from_under_another_time_signature():
    tree, again = page([BAR, SWUNG]), page([BAR, OTHER_WAY])
    other = page([BAR, BAR], time=(2, 2))
    assert two.take_agreed_rhythms(tree, other, {("P1", 0), ("P1", 1)}, again, []) == 0


def test_a_second_reading_under_another_time_is_no_witness_to_the_rhythm():
    """Two readings the writer fitted to different metres differ in every
    bar (`timed_apart`)."""
    tree, other = page([BAR, SWUNG]), page([BAR, BAR])
    again = page([BAR, OTHER_WAY], time=(2, 2))
    assert two.take_agreed_rhythms(tree, other, {("P1", 0), ("P1", 1)}, again, []) == 0


def test_two_engines_takes_a_rhythm_that_does_not_add_up_from_three_readings_alike(scan, tmp_path):
    first = Canned({"page001": page([BAR, _rhythm(2, 4, 4, 4)])})
    second = Thrice({"page001": page([BAR, BAR])})
    result = run_thrice(scan, tmp_path, first, second)
    assert _bars(result) == [["C4", "D4", "E4", "F4"]] * 2
    assert [e.onset for e in notes.staves(ET.parse(result.musicxml))[0].bars[1].notes] == [0, 1, 2, 3]
    listed = [d for d in result.doubts if d.kind == two.ENGINES_DIFFER]
    assert [(d.measure, d.resolved) for d in listed] == [(1, two.TOOK)]


def _checker_said(main, others):
    """The checking engine's own sidecar for one page: its main reading held
    against each of its other readings, as `transcribe` lists them."""
    from sheeets.transcribe import disagreements

    return [d for label, tree in others.items() for d in disagreements(main, tree, 1, label)[0]]


def test_a_bar_one_of_the_checker_s_own_readings_holds_is_marked_and_no_note_changes():
    """The checker is read three ways and is often not of one mind.  Where one
    of its other readings is exactly the bar the file holds, the file's bar
    was right on 118 of 121 such bars against the answer keys (2026-11-13: 32
    of 34 on real piano systems, 86 of 87 on engraved percussion, generated
    music and the repeat cases), where 16 to 70 % of the open bars the engines
    differ on were wrong."""
    from sheeets.transcribe import Doubt

    tree = page([BAR, BAR, BAR])
    other = page([BAR, other_bar(), other_bar()])          # the checker's file: its main reading
    said = _checker_said(other, {"levels-fit30": page([BAR, BAR, other_bar()]),
                                 "levels-fit20": page([BAR, BAR, other_bar()])})
    doubts = [Doubt(two.ENGINES_DIFFER, "x", part="P1", staff=1, measure=1),
              Doubt(two.ENGINES_DIFFER, "y", part="P1", staff=1, measure=2),
              Doubt("metre", "z", part="P1", measure=1),
              Doubt(two.ENGINES_DIFFER, "no bar")]
    before = ET.tostring(tree.getroot())
    assert two.checker_marks(tree, other, said, doubts) == (1, 2)
    assert [d.checker_agrees for d in doubts] == [2, 0, None, None]
    assert "2 of audiveris's other readings" in doubts[0].detail and doubts[1].detail == "y"
    assert ET.tostring(tree.getroot()) == before and len(doubts) == 4


def test_the_checker_s_first_reading_counts_when_its_own_vote_replaced_it():
    """`combine` puts another reading's bar in the checker's file where its
    main reading does not add up; the main reading it replaced is still one
    of its readings, and is rebuilt from what the sidecar says differed."""
    from sheeets.transcribe import READINGS_DISAGREE, Doubt

    tree = page([BAR, BAR])
    main = page([BAR, BAR])                                # as read; then replaced by fit30's bar
    said = _checker_said(main, {"levels-fit30": page([BAR, other_bar()])})
    said.append(Doubt(READINGS_DISAGREE, "the file holds the levels-fit30 reading", page=1,
                      part="P1", measure=1, resolved="used the reading at levels-fit30"))
    doubts = [Doubt(two.ENGINES_DIFFER, "x", part="P1", staff=1, measure=1)]
    assert two.checker_marks(tree, page([BAR, other_bar()]), said, doubts) == (1, 1)
    assert doubts[0].checker_agrees == 1


def test_a_bar_the_checker_s_own_reading_holds_is_looked_at_last():
    """Ordering only: every doubt is still in the list.  A bar the first
    engine read differently the second time used to stay first whatever the
    checker said (of the 11 such bars on all the sets 2 were wrong, against 1
    of the 110 the second reading agreed on).  Since 2026-11-13 the mark puts
    it last as well: with the fresh hundred's 5 of 5 that is 14 right of 16,
    nowhere near the 77 % wrong of the bars it stood among."""
    from sheeets.transcribe import Doubt

    doubts = [Doubt(two.ENGINES_DIFFER, "a", measure=4, confidence=0.2, checker_agrees=1),
              Doubt(two.ENGINES_DIFFER, "b", measure=6, confidence=0.9, checker_agrees=0),
              Doubt(two.ENGINES_DIFFER, "c", measure=7),
              Doubt(two.ENGINES_DIFFER, "d", measure=2, confidence=0.5, reread_differs=True,
                    checker_agrees=2),
              Doubt(two.ENGINES_DIFFER, "e", measure=1, confidence=0.7, reread_differs=True)]
    assert two.review_order(doubts) == [4, 1, 2, 0, 3]


def test_two_engines_marks_the_bars_the_checker_s_other_reading_holds(scan, tmp_path):
    first = Canned({"page001": page([BAR, BAR])})
    second = Thrice({"page001": page([BAR, other_bar()]), "page001-large": page([BAR, BAR])})
    result = run_thrice(scan, tmp_path, first, second)
    listed = [d for d in result.doubts if d.kind == two.ENGINES_DIFFER]
    assert [(d.measure, d.checker_agrees) for d in listed] == [(1, 1)]
    assert json.loads(Path(result.report).read_text())["doubts"][result.doubts.index(listed[0])][
        "checker_agrees"] == 1
    assert _bars(result) == [["C4", "D4", "E4", "F4"]] * 2


def test_two_readings_with_nothing_in_a_bar_are_not_two_readings_of_it():
    """A bar the file holds empty is not vouched for by a checker's reading
    that is empty too: on the repeat-sign cases both engines read nothing
    where a two-bar sign stood, and both such bars were wrong (2026-11-13)."""
    from sheeets.transcribe import Doubt

    empty = note(bar_rest=True)
    tree = page([BAR, empty])
    other = page([BAR, other_bar()])
    said = _checker_said(other, {"levels-fit30": page([BAR, empty])})
    doubts = [Doubt(two.ENGINES_DIFFER, "x", part="P1", staff=1, measure=1)]
    assert two.checker_marks(tree, other, said, doubts) == (0, 0)
    assert doubts[0].checker_agrees is None and doubts[0].detail == "x"


# ------------------------------------------- staves the engines count differently


def _four(step, octave):
    """A bar of four quarter notes on one pitch."""
    return note(step, octave) * 4


_UPPER = [_four("C", 5), _four("D", 5), _four("E", 5)]
_LOWER = [_four("C", 3), _four("D", 3), _four("E", 3)]


def test_a_staff_the_second_engine_did_not_read_leaves_the_other_compared_bar_by_bar():
    """On 100 real piano systems 16 were not compared at all because the
    engines found different numbers of staves (13) or Audiveris read nothing
    (3), and 44 of the 46 wrong bars with no doubt on them were in those 16.
    With the staves matched by the notes they share, 13 of the 16 are compared
    on at least one staff: 70 bars listed, 34 of the 67 on a staff of the key
    wrong, and the 46 came down to 3 with nothing said and 5 in a line said
    to be unchecked (2026-11-13).  On the held-out hundred, run once: 8 of 13
    compared, 23 bars listed, 5 of the 20 on a staff of the key wrong."""
    tree = page(_UPPER, _LOWER)
    other = page([_four("C", 3), _four("D", 3), _four("F", 3)])
    found, compared, agreed, unchecked = two.compare_staves(tree, other, _spans(3))
    differ = [d for d in found if d.kind == two.ENGINES_DIFFER and d.measure is not None]
    assert [(d.part, d.measure) for d in differ] == [("P2", 2)]
    assert "audiveris" in differ[0].suggestions[0]
    assert (compared, agreed) == (3, 2)
    left = [d for d in found if d.kind == two.NOT_CHECKED]
    assert [(d.part, d.measure, d.number, d.page) for d in left] == [("P1", 0, "1", 1)]
    assert "bars 1 to 3" in left[0].detail
    assert unchecked == [("P1", 1, 0), ("P1", 1, 1), ("P1", 1, 2)]
    said = [d for d in found if d.kind == two.ENGINES_DIFFER and d.measure is None]
    assert len(said) == 1 and "P2" in said[0].detail and "P1" in said[0].detail
    assert two.compare_engines(tree, other, _spans(3))[1:] == (3, 2)


def test_staff_matching_is_each_staff_with_itself_where_the_engines_read_the_same_staves():
    """The check on the rule: over every file both engines read with the same
    number of staves (84 piano systems, 30 engraved files of two to six
    staves, one fleet case), all staves together or one alone against the
    rest, it paired no staff with another than its own: 0 exceptions."""
    staves = notes.staves(page(_UPPER, _LOWER))
    assert two.match_staves(staves, staves) == [(0, 0), (1, 1)]
    assert two.match_staves(staves, staves[1:]) == [(1, 0)]


def test_staves_are_not_matched_where_two_pairings_are_close():
    mine = notes.staves(page(_LOWER, _LOWER))
    assert two.match_staves(mine, notes.staves(page(_LOWER))) == []
    found, compared, _agreed, unchecked = two.compare_staves(
        page(_LOWER, _LOWER), page(_LOWER), _spans(3))
    assert compared == 0 and len(unchecked) == 6
    assert [d.measure for d in found if d.kind == two.ENGINES_DIFFER] == [None]
    assert [(d.part, d.measure) for d in found if d.kind == two.NOT_CHECKED] == [("P1", 0), ("P2", 0)]


def test_a_few_shared_notes_do_not_match_two_staves():
    """Among the piano systems compared today a staff shared up to 3 notes
    with the *other* staff of the second engine where it shared none with its
    own; with fewer than 5 asked for, a staff alone was matched wrongly twice."""
    mine = notes.staves(page([_four("C", 5)], [_four("C", 3)]))
    assert two.match_staves(mine, notes.staves(page([_four("C", 3)]))) == []


def test_staves_that_match_out_of_order_are_not_compared():
    mine = notes.staves(page(_UPPER, _LOWER))
    assert two.match_staves(mine, notes.staves(page(_LOWER, _UPPER))) == []


def test_one_staff_the_second_engine_wrote_as_parts_that_never_play_together_is_compared_as_one():
    """Eight engraved percussion files (five clean, three photocopied): one
    staff to a line, which Audiveris wrote as two to four parts by the label
    it read on each line, every bar with notes in one of them only."""
    rest = note(duration=16, bar_rest=True)
    tree = page([_tune(0), _tune(1), _tune(2), _tune(3)])
    other = page([_tune(0), rest, rest, _tune(3)], [rest, _tune(1), _tune(9), rest])
    found, compared, agreed, unchecked = two.compare_staves(tree, other, _spans(4))
    assert [d.measure for d in found if d.kind == two.ENGINES_DIFFER and d.measure is not None] == [2]
    assert (compared, agreed, unchecked) == (4, 3, [])
    assert not [d for d in found if d.kind == two.NOT_CHECKED]
    said = [d for d in found if d.kind == two.ENGINES_DIFFER and d.measure is None]
    assert len(said) == 1 and "never play in the same bar" in said[0].detail


def test_parts_that_play_in_the_same_bar_are_not_one_staff():
    rest = note(duration=16, bar_rest=True)
    assert two.as_one_staff(notes.staves(page([_tune(0), _tune(1)], [_tune(5), rest]))) is None
    assert two.as_one_staff(notes.staves(page([_tune(0), _tune(1)]))) is None


def test_bars_on_a_page_the_second_engine_could_not_read_are_counted_as_unchecked():
    tree = page([_tune(0), _tune(1), _tune(2)])
    tree.getroot().find("part").findall("measure")[2].insert(0, ET.fromstring('<print new-page="yes"/>'))
    other = page([_tune(0), _tune(1)])
    found, compared, agreed, unchecked = two.compare_staves(tree, other, _spans(2, 1), unread={2})
    assert (compared, agreed, unchecked) == (2, 2, [("P1", 1, 2)])
    assert not [d for d in found if d.kind == two.NOT_CHECKED]      # the page's own doubt says it
    assert [d.page for d in found if d.kind == two.ENGINES_DIFFER] == [2]


def test_a_part_a_later_page_adds_does_not_stop_the_others_being_compared():
    tree = page([_tune(0), _tune(1), _tune(2)], [note(rest=True) * 4, note(rest=True) * 4, _tune(3)])
    tree.getroot().find("part").findall("measure")[2].insert(0, ET.fromstring('<print new-page="yes"/>'))
    other = page([_tune(0), _tune(1), _tune(0)])
    spans = _spans(2, 1)
    spans[1].parts = 2
    added = two.rest_beside(tree, spans, other)
    assert added == {"P2"} and len(other.getroot().findall("part")) == 2
    found, compared, agreed, unchecked = two.compare_staves(tree, other, spans, added=added)
    assert (compared, agreed, unchecked) == (3, 2, [("P2", 1, 2)])     # not its resting bars
    assert [(d.kind, d.part, d.measure) for d in found] == [
        (two.ENGINES_DIFFER, "P1", 2), (two.NOT_CHECKED, "P2", 2)]


def test_a_staff_only_a_later_page_of_the_second_reading_has_is_left_out_of_it():
    tree = page([_tune(0), _tune(1), _tune(2)])
    again = page([_tune(0), _tune(1), _tune(2)], [note(rest=True) * 4, note(rest=True) * 4, _tune(3)])
    twice = _spans(2, 1)
    twice[1].parts = 2
    assert two.same_parts(tree, _spans(2, 1), again, twice) == set()
    assert [p.get("id") for p in again.getroot().findall("part")] == ["P1"]


def test_a_part_the_second_reading_has_nothing_of_is_not_read_differently_by_it():
    tree = page([_tune(0), _tune(1)], [note(rest=True) * 4, _tune(3)])
    spans = _spans(1, 1)
    spans[1].parts = 2
    again = page([_tune(0), _tune(2)])
    two.same_parts(tree, spans, again, _spans(1, 1))
    found = two.reread_doubts(tree, again, [("P1", 1, 1), ("P2", 1, 1)], spans)
    assert [(d.part, d.measure) for d in found] == [("P1", 1)]


def test_files_that_differ_from_their_first_page_on_are_given_no_part():
    tree, other = page([BAR], [BAR]), page([BAR])
    spans = _spans(1)
    spans[0].parts = 2
    assert two.rest_beside(tree, spans, other) == set()
    assert len(other.getroot().findall("part")) == 1


def test_a_line_nothing_checked_is_one_doubt_naming_its_bars():
    tree = page([BAR, BAR, BAR, BAR])
    tree.getroot().find("part").findall("measure")[2].insert(0, ET.fromstring('<print new-system="yes"/>'))
    found = two.not_checked_doubts(tree, _spans(4), [("P1", 1, m) for m in range(4)], "why")
    assert [(d.kind, d.part, d.staff, d.measure, d.number) for d in found] == [
        (two.NOT_CHECKED, "P1", None, 0, "1"), (two.NOT_CHECKED, "P1", None, 2, "3")]
    assert "bars 3 to 4" in found[1].detail and "why" in found[1].detail
    (one,) = two.not_checked_doubts(tree, _spans(4), [("P1", 1, 3)], "why")
    assert one.detail.startswith("bar 4 of this line has not been checked") and one.measure == 3


def test_a_file_checked_on_one_staff_of_two_keeps_every_note_and_counts_the_other_unchecked(
        scan, tmp_path):
    first = Canned({"page001": page(_UPPER, _LOWER)})
    second = Canned({"page001": page([_four("C", 3), _four("D", 3), _four("F", 3)])})
    result = run(scan, tmp_path, first, second)
    assert [[e.pitch for bar in staff.bars for e in bar.notes]
            for staff in notes.staves(ET.parse(result.musicxml))] == [
        ["C5"] * 4 + ["D5"] * 4 + ["E5"] * 4, ["C3"] * 4 + ["D3"] * 4 + ["E3"] * 4]
    report = json.loads(Path(result.report).read_text())
    assert report["readings"] == {"bars_compared": 3, "bars_agreed": 2, "bars_unchecked": 3}
    assert "3 bar(s) not checked by a second engine" in result.summary()


def test_when_the_second_engine_reads_nothing_every_line_is_listed_as_not_checked(scan, tmp_path):
    """Three of 100 real piano systems, and before this the sidecar held a
    warning and no doubt: every bar of them passed unlisted."""
    result = run(scan, tmp_path, Canned({"page001": page([BAR, BAR])}), Canned({"page001": None}))
    left = [d for d in result.doubts if d.kind == two.NOT_CHECKED]
    assert [(d.part, d.measure, d.page) for d in left] == [("P1", 0, 1)]
    assert "bars 1 to 2" in left[0].detail
    assert json.loads(Path(result.report).read_text())["readings"]["bars_unchecked"] == 2


def test_an_unchecked_bar_the_first_engine_read_two_ways_is_listed_on_its_own(scan, tmp_path):
    """Where no second engine checked a bar, the first engine's own second
    reading is the only other witness.  On the 16 piano systems nothing was
    compared on: of 47 unchecked bars on a staff of the key it differed on 11,
    6 of them wrong, against 5 wrong of the 36 it read the same.  On the
    held-out hundred, run once: 35 of 80, 24 of them wrong, against 8 of 45."""
    first = _CannedTwice({"page001": page([BAR, BAR, BAR])},
                         {"page001": page([BAR, other_bar(), BAR])})
    result = run(scan, tmp_path, first, Canned({"page001": None}))
    listed = [d for d in result.doubts if d.kind == two.REREAD_DIFFERS]
    assert [(d.part, d.staff, d.measure, d.page) for d in listed] == [("P1", 1, 1, 1)]
    assert "second reading" in listed[0].suggestions[0] and "G4" in listed[0].suggestions[0]
    assert _bars(result)[1] == ["C4", "D4", "E4", "F4"]          # the first reading stays


def test_a_second_reading_is_listed_only_on_bars_nothing_checked():
    tree, again = page([BAR, BAR, BAR]), page([BAR, other_bar(), other_bar()])
    found = two.reread_doubts(tree, again, [("P1", 1, 2)], _spans(3))
    assert [(d.kind, d.measure, d.number) for d in found] == [(two.REREAD_DIFFERS, 2, "3")]
    assert two.reread_doubts(tree, again, [], _spans(3)) == []


# ------------------------------------------- the key signature, as printed


NEW_LINE = '<print new-system="yes"/>'
SHARPS_BAR = note("F", alter=1) + note("C", alter=1) + note("G", alter=1) + note("B")
NATURALS_BAR = note("F") + note("C") + note("G") + note("B")


def _piano_line(y, *items, clefs=("clef_G2", "clef_F4")):
    """Two staves of detections, one under the other, each a clef and then
    the (class, x) pairs."""
    return [d for k, clef in enumerate(clefs) for d in _line(y + 200 * k, (clef, 10), *items)]


def _faint(dets, cls, conf=0.2):
    return [{**d, "conf": conf} if d["cls"] == cls else d for d in dets]


def test_a_lines_key_is_what_every_staff_opens_with_and_what_the_second_engine_has_there(tmp_path):
    """What `frame.keys_as_printed` is given: per line of each page, the
    signature each staff opens with in Copisteria's detections and the key
    Audiveris has at the same line of the same page.  A second box on a
    signature, under 0.5, is not a second signature.  On the fresh hundred
    88 systems could be read so, and 164 of their 181 staves opened with one
    signature at 0.5 or over."""
    tree = page([BAR, BAR, NEW_LINE + BAR], [BAR, BAR, NEW_LINE + BAR])
    other = page([BAR, BAR, NEW_LINE + BAR], [BAR, BAR, NEW_LINE + BAR], key=3)
    _dets(tmp_path, 1,
          _faint(_piano_line(100, ("keySig_3s", 40), ("keySig_2s", 44), ("note_quarter", 100)),
                 "keySig_2s"),
          _piano_line(500, ("keySig_3s", 40), ("note_quarter", 100)))
    lines = two.key_lines(tree, _spans(3), tmp_path, other, _spans(3))
    assert [(line.page, line.first, line.measures, line.printed, line.second, line.plain)
            for line in lines] == [(1, 0, 2, (3, 3), 3, True), (1, 2, 1, (3, 3), 3, True)]


def test_a_signature_one_staff_lacks_or_one_seen_later_in_the_line_is_said(tmp_path):
    """A signature after a barline is a change of key whose bar the
    detections do not give; seen at any confidence, the line is not plain.
    One line of the fresh hundred had two such boxes (0.28 and 0.22), and
    the signature it opened with was not the key's.  A courtesy signature at
    the end of a line is the next line's."""
    tree = page([BAR, NEW_LINE + BAR, NEW_LINE + BAR], [BAR, NEW_LINE + BAR, NEW_LINE + BAR])
    faint = _faint(_piano_line(
        500, ("keySig_3s", 40), ("note_quarter", 100), ("barLine_single", 150),
        ("keySig_6f", 170), ("note_quarter", 220)), "keySig_6f")
    _dets(tmp_path, 1,
          _line(100, ("clef_G2", 10), ("keySig_3s", 40), ("note_quarter", 100))
          + _line(300, ("clef_F4", 10), ("note_quarter", 100)),
          faint,
          _piano_line(900, ("keySig_3s", 40), ("note_quarter", 100), ("barLine_single", 300),
                      ("keySig_1f", 320)))
    lines = two.key_lines(tree, _spans(3), tmp_path)
    assert [(line.printed, line.second, line.plain) for line in lines] == [
        ((3, None), None, True), ((3, 3), None, False), ((3, 3), None, True)]


def test_a_page_whose_lines_cannot_be_counted_gives_no_line(tmp_path):
    """Three staves in the file and two clefs on the page (the fragment of a
    vocal staff above a piano system; 12 of the fresh hundred gave no line),
    or the second
    engine with another number of lines: nothing is said of the first, and
    the second engine's key is unknown on the other."""
    three = page([BAR], [BAR], [BAR])
    _dets(tmp_path, 1, _piano_line(100, ("keySig_3s", 40), ("note_quarter", 100)))
    assert two.key_lines(three, _spans(1), tmp_path) == []
    tree = page([BAR, BAR], [BAR, BAR])
    other = page([BAR, NEW_LINE + BAR], [BAR, NEW_LINE + BAR], key=3)
    lines = two.key_lines(tree, _spans(2), tmp_path, other, _spans(2))
    assert [(line.printed, line.second) for line in lines] == [((3, 3), None)]
    uneven = page([BAR, BAR], [BAR, BAR], key=3)
    uneven.getroot().findall("part")[1].find("measure/attributes/key/fifths").text = "2"
    lines = two.key_lines(tree, _spans(2), tmp_path, uneven, _spans(2))
    assert [line.second for line in lines] == [None]


def test_the_key_the_page_prints_is_set_before_the_engines_are_compared(scan, tmp_path):
    """Under the file's own key every bar holding a note the signature alters
    was a bar the engines differ on, and the doubt that said what the page
    prints was one more.  Set first, the bars are compared under the printed
    key: on the five systems of the fresh hundred the open doubts went from
    50 to 29 and the files from 126 to 270 of 337 notes right."""
    _dets(tmp_path / "work" / "first" / "pages", 1,
          _line(100, ("clef_G2", 10), ("keySig_3s", 40), ("note_quarter", 100)))
    first = Canned({"page001": page([NATURALS_BAR, NATURALS_BAR])})
    second = Canned({"page001": page([SHARPS_BAR, SHARPS_BAR], key=3)})
    result = run(scan, tmp_path, first, second)
    tree = ET.parse(result.musicxml)
    assert [k.findtext("fifths") for k in tree.getroot().iter("key")] == ["3"]
    assert [e.pitch for e in notes.staves(tree)[0].bars[1].notes] == ["F#4", "C#4", "G#4", "B4"]
    assert [(d.kind, d.measure, bool(d.resolved)) for d in result.doubts
            if d.kind in ("written-as-printed", two.PRINTED, two.ENGINES_DIFFER)] == [
        ("written-as-printed", 0, True)]
    assert (result.compared, result.agreed) == (2, 2)


def test_a_key_the_second_engine_did_not_read_stays_a_doubt_and_the_file_is_as_read(scan, tmp_path):
    _dets(tmp_path / "work" / "first" / "pages", 1,
          _line(100, ("clef_G2", 10), ("keySig_3s", 40), ("note_quarter", 100)))
    first = Canned({"page001": page([NATURALS_BAR, NATURALS_BAR])})
    second = Canned({"page001": page([NATURALS_BAR, NATURALS_BAR], key=2)})
    result = run(scan, tmp_path, first, second)
    tree = ET.parse(result.musicxml)
    assert [k.findtext("fifths") for k in tree.getroot().iter("key")] == ["0"]
    assert [(d.kind, d.suggestions) for d in result.doubts if d.kind == two.PRINTED] == [
        (two.PRINTED, ["key signature 3 sharps"])]


def test_a_key_that_cannot_be_set_costs_a_warning_not_the_reading(scan, tmp_path, monkeypatch):
    def broken(*args, **kwargs):
        raise ValueError("no such line")
    monkeypatch.setattr(two, "key_lines", broken)
    result = run(scan, tmp_path, Canned({"page001": page([BAR])}), Canned({"page001": page([BAR])}))
    assert result.measures == 1
    assert any("key signature" in w and "no such line" in w for w in result.warnings)


# ------------------------------- a page the second engine read with other staves


def test_a_page_the_second_engine_read_with_other_staves_and_no_fewer_bars_is_offered_not_taken():
    """Seven systems of the fresh hundred came back from Copisteria as three
    staves or one where the page has two, with fewer bars than the page or as
    many, and from Audiveris as two staves with no fewer bars: 135 notes are
    in bars those files lack.  Handing the system to Audiveris, measured
    against the keys (2026-11-13): 166 notes right before and 162 after, 5
    systems better and 2 worse (-20 and -14); on the first hundred 332 and
    311, 1 better, 1 the same, 5 worse.  With "more bars" asked for, 147 and
    138 (4 better, 2 worse).  Audiveris alone is 0.50 on that hundred.  So
    the file is left as it is and the doubt that says the staves differ
    carries Audiveris's reading of the page as its suggestion."""
    tree = page(_UPPER[:2], _LOWER[:2], [BAR, BAR])
    other = page(_UPPER, _LOWER)
    found = two.compare_staves(tree, other, _spans(2))[0]
    before = ET.tostring(tree.getroot())
    assert two.offer_other_staves(found, tree, other, _spans(2), _spans(3)) == 1
    (said,) = [d for d in found if d.kind == two.ENGINES_DIFFER and d.measure is None]
    assert not said.resolved
    assert [s for s in said.suggestions if "audiveris's reading of page 1" in s
            and "2 staves" in s and "3 bars" in s and "3 staves" in s and "2 bars" in s]
    assert ET.tostring(tree.getroot()) == before


def test_a_page_the_second_engine_read_with_fewer_bars_or_the_same_staves_is_not_offered():
    """Of the eight systems of the fresh hundred whose staves the engines
    count differently, the one where Audiveris wrote fewer bars is the one
    where its file is 55 notes worse."""
    tree = page(_UPPER, _LOWER, [BAR, BAR, BAR])
    fewer = page(_UPPER[:2], _LOWER[:2])
    found = two.compare_staves(tree, fewer, _spans(3))[0]
    assert two.offer_other_staves(found, tree, fewer, _spans(3), _spans(2)) == 0
    same = page(_UPPER, _LOWER, [BAR, BAR, BAR])
    found = two.compare_staves(tree, same, _spans(3))[0]
    assert two.offer_other_staves(found, tree, same, _spans(3), _spans(3)) == 0
    assert not [s for d in found for s in d.suggestions if "reading of page" in s]
    rest = note(duration=16, bar_rest=True)      # one staff written as parts: not other staves
    one = page([_tune(0), _tune(1)])
    as_parts = page([_tune(0), rest], [rest, _tune(1)])
    found = two.compare_staves(one, as_parts, _spans(2))[0]
    assert two.offer_other_staves(found, one, as_parts, _spans(2), _spans(2)) == 0


def test_two_engines_offers_the_second_engines_page_and_writes_the_first_engines(scan, tmp_path):
    first = Canned({"page001": page(_UPPER[:2], _LOWER[:2], [BAR, BAR])})
    second = Canned({"page001": page(_UPPER, _LOWER)})
    result = run(scan, tmp_path, first, second)
    assert len(notes.staves(ET.parse(result.musicxml))) == 3 and result.measures == 2
    (said,) = [d for d in result.doubts if d.kind == two.ENGINES_DIFFER and d.measure is None]
    assert any("audiveris's reading of page 1" in s for s in said.suggestions)


# ------------------------------------- the second engine as the frame's witness


def test_bars_the_second_engine_holds_note_for_note_are_named_by_part_staff_and_measure():
    """`agreed_bars` is what `set_frame` keeps printed values out of: the bars
    with notes that both files hold alike, paired as the comparison pairs
    them.  A bar of rest both wrote is no witness to anything."""
    rest = '<note><rest measure="yes"/><duration>16</duration></note>'
    tree = page([BAR, other_bar(), rest, BAR])
    other = page([BAR, BAR, rest, BAR])
    assert two.agreed_bars(tree, other) == {("P1", 1, 0), ("P1", 1, 3)}


def test_the_second_engine_is_read_before_the_frame_is_set_and_is_its_witness(scan, tmp_path,
                                                                             monkeypatch):
    """The frame and the rhythm are set from Copisteria's own detections
    before anything is compared, and until 2026-11-13 before the second
    engine was read at all.  One of their rules now wants to know which bars
    the second engine read as the file has them (`rhythm.as_read`), so it is
    read first and handed to `set_frame`; a second engine that read nothing
    hands it nothing and the frame is set as it was."""
    seen = []
    real = two.set_frame

    def watched(tree, spans, readings, doubts, warnings=None, other=None):
        seen.append(other)
        return real(tree, spans, readings, doubts, warnings, other)
    monkeypatch.setattr(two, "set_frame", watched)
    result = run(scan, tmp_path, Canned({"page001": page([BAR, BAR])}),
                 Canned({"page001": page([BAR, other_bar()])}))
    assert len(seen) == 1 and seen[0] is not None
    assert [[e.pitch for e in bar.notes] for bar in notes.staves(seen[0])[0].bars] \
        == [[e.pitch for e in bar.notes] for bar in notes.staves(page([BAR, other_bar()]))[0].bars]
    assert [d.measure for d in result.doubts if d.kind == two.ENGINES_DIFFER] == [1]

    seen.clear()
    result = run(scan, tmp_path / "alone", Canned({"page001": page([BAR, BAR])}), Canned({}))
    assert seen == [None]
    assert any("read nothing" in line for line in result.warnings)


def test_the_heads_the_page_prints_are_held_against_the_file_after_the_crossed_copy(
        scan, tmp_path, monkeypatch):
    """`noteheads.as_printed` runs once, after the second engine's heads are
    copied (so the file's own crosses on a line can witness), with the
    second engine's file where there is one and None where it read
    nothing; what it returns is in the sidecar."""
    from sheeets import noteheads
    seen = []

    def watched(tree, spans, readings, images, other=None):
        seen.append(other)
        return [{"kind": noteheads.UNSURE, "detail": "seen", "page": 1, "part": "P1",
                 "staff": None, "measure": 0, "number": "1", "suggestions": [],
                 "resolved": ""}]
    monkeypatch.setattr(noteheads, "as_printed", watched)
    result = run(scan, tmp_path, Canned({"page001": page([BAR, BAR])}),
                 Canned({"page001": page([BAR, other_bar()])}))
    assert len(seen) == 1 and seen[0] is not None
    assert [(d.kind, d.measure) for d in result.doubts if d.kind == noteheads.UNSURE] \
        == [(noteheads.UNSURE, 0)]
    seen.clear()
    result = run(scan, tmp_path / "alone", Canned({"page001": page([BAR, BAR])}), Canned({}))
    assert seen == [None]
    assert any(d.kind == noteheads.UNSURE for d in result.doubts)


def test_heads_that_cannot_be_read_off_the_page_cost_a_warning_not_the_reading(
        scan, tmp_path, monkeypatch):
    from sheeets import noteheads

    def broken(*args, **kwargs):
        raise ValueError("no picture")
    monkeypatch.setattr(noteheads, "as_printed", broken)
    result = run(scan, tmp_path, Canned({"page001": page([BAR])}),
                 Canned({"page001": page([BAR])}))
    assert result.measures == 1
    assert any("notehead" in w and "no picture" in w for w in result.warnings)


def _one_line_scan(tmp_path, *five_line):
    from make_fixture import draw_page

    folder = tmp_path / "lines"
    folder.mkdir()
    draw_page(staves=4, space=20, width=2480, height=2000, top=300, left=250, joined=False,
              lines=1).convert("L").save(folder / "a.png")
    for name in five_line:
        draw_page(staves=4, space=20, width=2480, height=2000, top=300, left=250,
                  joined=False).convert("L").save(folder / name)
    return folder


def _middle_line_bar():
    return note("B") * 4


def test_only_a_page_whose_staves_print_one_line_is_found_to_be_drawn_round(tmp_path):
    scan = _one_line_scan(tmp_path, "b.png")
    found = two.one_line_pages(scan, tmp_path / "work" / "first", None, 300.0, None)
    assert found == {1: 4}


def test_a_one_line_staff_is_read_with_four_lines_drawn_and_written_on_one_line(tmp_path):
    """Measured on the engraved one-line snare parts: Copisteria read none of
    664 notes off the page as printed and 618 off the page with four lines
    drawn round each single line (NOTES.md)."""
    scan = _one_line_scan(tmp_path)
    first = Canned({"page001": page([_middle_line_bar(), _middle_line_bar()])})
    second = Canned({"page001": page([_middle_line_bar(), _middle_line_bar()])})
    result = run(scan, tmp_path, first, second)
    assert first.calls == ["page001-deskew-oneline"]
    tree = ET.parse(result.musicxml)
    assert tree.getroot().findtext("part/measure/attributes/staff-details/staff-lines") == "1"
    shown = {(u.findtext("display-step"), u.findtext("display-octave"))
             for u in tree.iter("unpitched")}
    assert shown == {("E", "4")} and not list(tree.iter("pitch"))
    said = [d for d in result.doubts if d.kind == "one-line-staff"]
    assert len(said) == 1 and said[0].page == 1 and said[0].resolved


def test_a_page_of_five_line_staves_is_read_as_it_always_was(tmp_path):
    from make_fixture import draw_page

    folder = tmp_path / "five"
    folder.mkdir()
    draw_page(staves=4, space=20, width=2480, height=2000, top=300, left=250,
              joined=False).convert("L").save(folder / "a.png")
    first = Canned({"page001": page([BAR])})
    result = run(folder, tmp_path, first, Canned({"page001": page([BAR])}))
    assert first.calls == ["page001-deskew"]
    assert not [d for d in result.doubts if d.kind == "one-line-staff"]


def _mixed_scan(tmp_path):
    """One page of four five-line staves, the third printed on one line from
    its left end, under a percussion clef."""
    from make_fixture import draw_page, one_line_stretch, staff_tops

    folder = tmp_path / "mixed"
    folder.mkdir()
    image = draw_page(staves=4, space=20, width=2480, height=2000, top=300, left=250,
                      joined=False)
    one_line_stretch(image, staff_tops(4, 20, 2000, 300)[2], 20, 250, 2360, clef_at=270)
    image.convert("L").save(folder / "a.png")
    return folder


def test_a_page_that_changes_between_five_lines_and_one_is_drawn_round_where_it_is_one(tmp_path):
    """The first proofread part: thirteen stretches of one line on four of
    six pages, none of them a page with no five-line staff, and none read."""
    scan = _mixed_scan(tmp_path)
    stretches = {}
    whole = two.one_line_pages(scan, tmp_path / "work" / "first", None, 300.0, None, stretches)
    assert whole == {} and list(stretches) == [1] and len(stretches[1]) == 1


def test_the_bars_of_a_stretch_are_written_on_one_line_and_the_rest_as_read(tmp_path, monkeypatch):
    scan = _mixed_scan(tmp_path)
    monkeypatch.setattr(two, "one_line_bars",
                        lambda tree, holder, spans, stretches: ({1: {0: {1}}}, []))
    first = Canned({"page001": page([BAR, _middle_line_bar(), BAR])})
    result = run(scan, tmp_path, first, Canned({"page001": page([BAR, _middle_line_bar(), BAR])}))
    # once with the lines drawn, once as printed for the bars on five lines
    assert first.calls == ["page001-deskew-oneline", "page001-deskew"]
    measures = ET.parse(result.musicxml).getroot().find("part").findall("measure")
    assert [m.findtext("attributes/staff-details/staff-lines") for m in measures] \
        == [None, "1", "5"]
    assert [len(m.findall("note/unpitched")) for m in measures] == [0, 4, 0]
    said = [d for d in result.doubts if d.kind == "one-line-staff"]
    assert len(said) == 1 and said[0].measure == 1 and said[0].resolved


def test_stretches_whose_bars_cannot_be_found_are_said_and_nothing_is_written(tmp_path):
    """A canned reading leaves no boxes, as a page whose reading does not
    line up leaves none that can be used: the file stays on five lines and
    an open doubt names the page."""
    scan = _mixed_scan(tmp_path)
    first = Canned({"page001": page([BAR, _middle_line_bar()])})
    result = run(scan, tmp_path, first, Canned({"page001": page([BAR, _middle_line_bar()])}))
    tree = ET.parse(result.musicxml)
    assert not list(tree.iter("staff-details"))
    said = [d for d in result.doubts if d.kind == "one-line-staff"]
    assert len(said) == 1 and said[0].page == 1 and not said[0].resolved


def test_the_five_line_bars_of_such_a_page_are_handed_to_the_plain_reading(tmp_path, monkeypatch):
    """`one_line.keep_as_printed` has the rule; here, that it is asked with
    the page read both ways and the bars on the stretches, and that a failure
    of it costs a warning and not the reading."""
    from sheeets import one_line

    scan = _mixed_scan(tmp_path)
    monkeypatch.setattr(two, "one_line_bars",
                        lambda tree, holder, spans, stretches: ({1: {0: {1}}}, []))
    asked = []

    def keep(tree, spans, bars_of, plain, plain_spans, plain_bars_of, placed, stretches):
        asked.append(([s.page for s in spans], [s.page for s in plain_spans], placed,
                      sorted(stretches)))
        return {}

    monkeypatch.setattr(one_line, "keep_as_printed", keep)
    bars = {"page001": page([BAR, _middle_line_bar(), BAR])}
    run(scan, tmp_path / "a", Canned(bars), Canned(bars))
    assert asked == [([1], [1], {1: {0: {1}}}, [1])]

    def broken(*args):
        raise ValueError("no")

    monkeypatch.setattr(one_line, "keep_as_printed", broken)
    result = run(scan, tmp_path / "b", Canned(bars), Canned(bars))
    assert any("were not read as printed" in line for line in result.warnings)
    assert len(ET.parse(result.musicxml).getroot().find("part").findall("measure")) == 3



def test_a_letter_said_not_to_be_written_is_settled_once_the_pages_text_has_written_it():
    """On the owner's part F stood at its bar, put there from the PDF's text,
    under an open doubt that said it was not written."""
    from xml.etree import ElementTree as ET

    from sheeets import drawn, two_engines
    from sheeets.transcribe import Doubt

    tree = ET.ElementTree(ET.fromstring(
        "<score-partwise><part id='P1'><measure number='1'><direction><direction-type>"
        "<rehearsal>F</rehearsal></direction-type></direction></measure></part></score-partwise>"))

    def said(letters):
        return Doubt(drawn.MARKS, f"rehearsal mark(s) {letters} are drawn on this page over a "
                                  "place the file has no known bar for; not written")

    written, half = said("F"), said("F G")
    two_engines.close_letters(tree, [written, half])
    assert written.resolved and not half.resolved


def test_read_twice_the_second_engine_is_not_asked_and_the_two_readings_are_compared(scan, tmp_path):
    """`thorough=False`, what the server and the command line do: measured on
    2026-12-04 (`NOTES.md`, "Is the second engine worth its time?")."""
    first, second = _twice(page([BAR, BAR]), page([BAR, other_bar()]), page([other_bar(), BAR]))
    result = two.read_with_two_engines(
        scan, tmp_path / "out.musicxml", first=first, second=second, readings=["plain"],
        workdir=tmp_path / "work", preview=False, thorough=False)
    assert second.calls == []
    assert [(d.kind, d.measure) for d in result.doubts] == [(two.REREAD_DIFFERS, 1)]
    assert "second engine" not in result.doubts[0].detail
    assert (result.compared, result.agreed, result.unchecked) == (2, 1, 0)
    assert result.engine.endswith("read twice")
    kept = ET.parse(tmp_path / "work" / "again" / two.AS_COMPARED)       # to take the bar from
    assert _bars_of(kept)[1] == ["C4", "D4", "E4", "G4"]


def test_read_twice_the_second_engine_still_writes_what_the_first_cannot_read(scan, tmp_path):
    second = Canned({"page001": page([BAR])})
    result = two.read_with_two_engines(
        scan, tmp_path / "out.musicxml", first=Canned({"page001": None}), second=second,
        readings=["plain"], workdir=tmp_path / "work", preview=False, thorough=False)
    assert second.calls and result.measures == 1


def test_a_bar_the_second_engine_read_nothing_in_is_unchecked_not_a_difference(scan, tmp_path):
    """The owner, 2026-12-04: "I have not seen a single case where the doubts
    page have the second engine be correct."  Most of those bars were empty."""
    rest = "<note><rest/><duration>4</duration></note>"
    first, second = _twice(page([BAR, BAR, BAR]), page([BAR, BAR, other_bar()]),
                           page([BAR, rest, rest]))
    result = run(scan, tmp_path, first, second)
    assert not [d for d in result.doubts if d.kind == two.ENGINES_DIFFER]
    assert [(d.kind, d.measure) for d in result.doubts
            if d.kind in (two.NOT_CHECKED, two.REREAD_DIFFERS)] == [
        (two.REREAD_DIFFERS, 2), (two.NOT_CHECKED, 1)]
    assert result.unchecked == 2


def test_a_bar_with_some_of_the_file_s_notes_is_still_a_difference(scan, tmp_path):
    """Its detail says "(empty)" too: no note the file lacks."""
    first, second = _twice(page([BAR]), page([BAR]), page([note("C") + note("D")]))
    result = run(scan, tmp_path, first, second)
    assert [d.kind for d in result.doubts] == [two.ENGINES_DIFFER]


def test_a_second_reading_under_another_clef_and_with_a_shorter_rest_is_still_lined_up_with_the_file():
    """A glockenspiel line under a clef with a 15 over it, which the second
    reading did not see, and a rest it counted otherwise: no note sounded the
    same, so the bars were paired with the wrong ones and 15 right bars of 44
    were asked about, as "no bar at all" or a rest against notes."""
    steps = "CDEFGAB"

    def music(clef, lower, rests):
        def at(n):
            n += 7 * 4 - lower
            return note(steps[n % 7], n // 7)
        tunes = [at(k) + at(k + 2) + at(k + 1) + at((3 * k) % 7) for k in range(8)]
        return page([*tunes[:4], *[note(rest=True, duration=16)] * rests, *tunes[4:]], clef=clef)

    tree, again = music(("G", 2), 0, 4), music(("F", 4), 12, 1)
    wanted = [("P1", 1, k) for k in range(12)]
    found = two.reread_doubts(tree, again, wanted, _spans(12))
    assert {d.measure for d in found} == {0, 1, 2, 3, 8, 9, 10, 11}
    assert all("another clef" in d.detail and not d.suggestions for d in found)


def test_staves_of_a_page_with_systems_of_one_and_of_two_go_with_the_barlines_over_them():
    """A part for two players prints the second staff only where it differs.  Taken two by
    two, its single lines went with the line before: 40 questions, none true (2027-01-02)."""
    rows = [(100 * k, 100 * k + 40) for k in range(4)]

    def lines(row, *xs):
        return [{"cls": "barLine_single", "conf": .9, "xyxy": [x, 100 * row, x + 2, 100 * row + 40]} for x in xs]

    dets = [*lines(0, 300, 600, 900), *lines(1, 300, 600, 900), *lines(2, 220, 500, 900), *lines(3, 400, 710, 900)]
    assert two._systems_of(dets, rows, 2, 3) == [0, 0, 1, 2]
    assert two._systems_of(dets, rows, 2, 2) is None        # two joins wanted, and one pair alike
    assert two._systems_of(dets, rows, 1, 4) is None
