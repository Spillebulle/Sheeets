"""The words above and below the staff, written at their bars.

No PDF and no engine here: a page's spans of text are built the way pymupdf
hands them over, and the first engine's reading the way Copisteria writes it
with boxes put in (`rhythm.boxed`).  A staff is 40 px tall (10 px a space) and
a bar 200 px wide throughout.
"""

from types import SimpleNamespace
from xml.etree import ElementTree as ET

from sheeets import marks, staff_text
from sheeets.staff_text import NOTE, Printed

TOP, BOTTOM = 200.0, 240.0          # the one staff's top and bottom line
BAR = 200.0


def _file(bars=4, extra=None):
    """One part of `bars` bars, four quarter notes each."""
    note = ("<note><pitch><step>C</step><octave>5</octave></pitch><duration>1</duration>"
            "<voice>1</voice><type>quarter</type></note>")
    inner = []
    for i in range(bars):
        head = "<attributes><divisions>1</divisions></attributes>" if i == 0 else ""
        inner.append(f'<measure number="{i + 1}">{head}{(extra or {}).get(i, "")}{note * 4}'
                     f'</measure>')
    return ET.ElementTree(ET.fromstring(
        '<score-partwise version="4.0"><part-list><score-part id="P1"><part-name>Drums'
        '</part-name></score-part></part-list><part id="P1">' + "".join(inner)
        + "</part></score-partwise>"))


def _reading(bars=4, top=TOP, named=True):
    """One line of `bars` bars, each with its box and four heads in it.  With
    `named` false the reading says a different number of systems than its
    lines, as a page that does not line up with its file does."""
    tokens, i = {}, 0
    for b in range(bars):
        left = 100.0 + b * BAR
        measure = {"cls": {"v": "measure"}, "box": [left, top, left + BAR, top + 40.0]}
        if b == 0:
            measure["clef"] = {"v": "clef_perc"}
        tokens[str(i)] = measure
        i += 1
        for n in range(4):
            x = left + 30.0 + n * 45.0
            tokens[str(i)] = {"cls": {"v": "note_quarter"}, "box": [x, top + 10, x + 12, top + 22]}
            i += 1
        tokens[str(i)] = {"cls": {"v": "barLine_single"},
                          "box": [left + BAR - 2, top, left + BAR + 2, top + 40.0]}
        i += 1
    return {"tokens": tokens, "staves": 1, "systems": 1 if named else 3}


def _span(bars=4):
    return SimpleNamespace(page=1, first_measure=0, measures=bars, parts=1, readings=1)


def _line(text, x, y, bold=False, italic=False, size=20.0, **more):
    """A line whose foot stands at `y`, `x` from the left."""
    return Printed(text, (x, y - size, x + 0.5 * size * len(text), y), size, bold, italic, **more)


def _write(lines, tree=None, bars=4, reading=None, **more):
    tree = tree if tree is not None else _file(bars)
    doubts, block = staff_text.write(
        tree, [_span(bars)], {1: reading or _reading(bars)}, {1: lines}, **more)
    return tree, doubts, block


def _directions(tree):
    return [(int(m.get("number")), d) for m in tree.getroot().iter("measure")
            for d in m.findall("direction")]


def _span_of(text, x, y, font="Arial", size=10.0, flags=0):
    return {"text": text, "font": font, "size": size, "flags": flags,
            "bbox": (x, y, x + 0.5 * size * len(text), y + size)}


# ------------------------------------------------------------ the PDF's lines


def test_words_set_together_are_one_line_and_two_texts_that_are_only_level_are_two():
    """On the first real part "Slow (shine)" and the "rit." after it were 0.8
    of the type's size apart on one baseline: two markings, over two bars."""
    lines = staff_text.lines_of([
        _span_of("Like a", 100, 50), _span_of("choral.", 133, 50),
        _span_of("rit.", 190, 50)])
    assert sorted(line.text for line in lines) == ["Like a choral.", "rit."]


def test_a_metronome_s_note_set_in_a_music_font_is_put_back_between_its_words():
    lines = staff_text.lines_of([
        _span_of("c.", 100, 50, "Arial-Bold"), _span_of("q", 112, 46, "Opus", 14.0),
        _span_of("= 34 (in 8)", 121, 50, "Arial-Bold")])
    assert len(lines) == 1
    assert lines[0].unit == "quarter" and lines[0].bold
    assert staff_text.shown(lines[0]) == "c. ♩ = 34 (in 8)"


def test_a_dynamic_and_every_other_sign_in_a_music_font_is_not_a_line_of_words():
    lines = staff_text.lines_of([_span_of("f", 100, 50, "Opus", 14.0),
                                 _span_of("l.v", 300, 50)])
    assert [line.text for line in lines] == ["l.v"]


def test_a_metronome_s_note_is_not_given_to_the_rehearsal_letter_beside_it():
    """The first version wrote "A (note) = 54": the letter stood nearer the
    note than the tempo word did, in another size on another baseline."""
    lines = staff_text.lines_of([
        _span_of("A", 96, 44, "Arial-Bold", 14.0), _span_of("Andante", 120, 50, "Arial-Bold"),
        _span_of("q", 161, 46, "Opus", 14.0), _span_of("= 54", 170, 50, "Arial-Bold")])
    assert sorted(staff_text.shown(line) for line in lines) == ["A", "Andante ♩ = 54"]


def test_the_lines_inside_one_drawn_frame_are_one_text():
    lines = staff_text.lines_of(
        [_span_of("Roll with soft sticks.", 100, 50), _span_of("Not with the tuba.", 100, 62)],
        frames=[(96, 47, 215, 75)])
    assert [line.text for line in lines] == ["Roll with soft sticks. Not with the tuba."]
    assert lines[0].boxed


def test_a_frame_close_round_its_number_still_frames_it():
    """A text's box is the height of its type, not of its letters.  One frame
    began 0.501 pt under the top of it, where 0.5 was allowed, and the bar
    number in it was taken out of the music as not printed."""
    span = dict(_span_of("90", 100, 50, "Arial-Bold"))
    x0, y0, x1, y1 = span["bbox"]
    close = (x0 - 2, y0 + 0.1 * span["size"], x1 + 2, y1 - 0.05 * span["size"])
    assert staff_text.lines_of([span], frames=[close])[0].boxed
    through = (x0 - 2, y0 + 0.4 * span["size"], x1 + 2, y1 + 4)
    assert not staff_text.lines_of([span], frames=[through])[0].boxed


# ------------------------------------------------------------------ what it is


def test_digits_alone_are_never_staff_text():
    """Bar numbers, page numbers, the count over a multi-bar rest, a tuplet's
    number, a fingering: each is something else's, or nobody's."""
    for text in ("17", "3", "402", "12."):
        assert staff_text.kind_of(_line(text, 0, 0)) is None


def test_how_the_beats_of_a_bar_are_grouped_is_staff_text():
    """"2+2+3" over a 7/8 and "2+3" over a 5/8, four bars of the owner's
    second part, were left out as digits and nothing said so."""
    for text in ("2+2+3", "2+3", "3 + 3 + 2", "(2+2+3)"):
        assert staff_text.kind_of(_line(text, 0, 0)) == "expression"
    assert staff_text.kind_of(_line("2-3", 0, 0)) is None


def test_a_chord_symbol_is_not_staff_text():
    for text in ("Cmaj7", "F#m", "Bb/D", "G7sus4"):
        assert staff_text.kind_of(_line(text, 0, 0)) is None
    assert staff_text.kind_of(_line("Chaos!", 0, 0)) == "expression"


def test_where_a_page_sets_its_tempos_bold_a_plain_tempo_word_is_not_one():
    """"Fast roll." in plain type on a page whose tempos are bold is how to
    play, and "Like a choral." in bold is the heading over the system."""
    assert staff_text.kind_of(_line("Fast roll.", 0, 0), None, True) == "expression"
    assert staff_text.kind_of(_line("Like a choral.", 0, 0, bold=True), None, True) == "tempo"
    assert staff_text.kind_of(_line("Fast", 0, 0)) == "tempo"


def test_a_change_of_instrument_is_known_by_its_to_or_by_the_instrument_named():
    names = lambda text: text.casefold() in ("tam-tam", "glockenspiel")   # noqa: E731
    assert staff_text.kind_of(_line("To Perc.", 0, 0), names) == "instrument"
    assert staff_text.kind_of(_line("Tam-tam", 0, 0), names) == "instrument"
    assert staff_text.kind_of(_line("(Loud!)", 0, 0), names) == "expression"
    # a catalogue of the percussion there is knows it without being told
    assert staff_text.kind_of(_line("Sus. Cym. (soft mallets)", 0, 0), None) == "instrument"


# --------------------------------------------------------------- where it goes


def test_a_text_is_written_over_the_bar_its_left_edge_stands_at():
    tree, doubts, block = _write([_line("l.v", 520, 190)])
    (number, made), = _directions(tree)
    assert number == 3 and made.get("placement") == "above"
    assert made.findtext("direction-type/words") == "l.v"
    assert block["items"][0]["written"] and block["items"][0]["measure"] == 2
    assert [d["resolved"] for d in doubts] == ["written as the original prints them"]
    assert "bar 3 'l.v'" in doubts[0]["detail"]


def test_a_text_under_the_staff_is_placed_below():
    tree, _doubts, _block = _write([_line("sim.", 320, 275, italic=True)])
    (number, made), = _directions(tree)
    assert number == 2 and made.get("placement") == "below"


def test_the_page_s_bold_and_upright_are_said_and_so_is_a_frame():
    """Verovio slants words over a staff unless told not to: the page's
    upright words came out italic until `font-style="normal"` was written."""
    tree, _d, _b = _write([_line("Chaos!", 320, 190, bold=True),
                           _line("dolce", 520, 190, italic=True),
                           _line("Soft sticks", 720, 190, boxed=True)])
    words = {w.text: w for _n, d in _directions(tree) for w in d.iter("words")}
    assert words["Chaos!"].get("font-weight") == "bold"
    assert words["Chaos!"].get("font-style") == "normal"
    assert words["dolce"].get("font-style") == "italic"
    assert words["dolce"].get("font-weight") is None
    assert words["Soft sticks"].get("enclosure") == "rectangle"


def test_a_metronome_mark_is_a_metronome_with_the_words_round_it_kept():
    line = _line(f"c. {NOTE} = 34 (in 8)", 300, 190, bold=True, unit="quarter")
    tree, _d, _b = _write([line])
    (number, made), = _directions(tree)
    assert number == 2
    kinds = [kind[0].tag for kind in made.findall("direction-type")]
    assert kinds == ["words", "metronome", "words"]
    assert made.findtext("direction-type/metronome/beat-unit") == "quarter"
    assert made.findtext("direction-type/metronome/per-minute") == "34"
    assert [w.text for w in made.iter("words")] == ["c.", "(in 8)"]
    assert made.find("sound") is None       # "c. 34 (in 8)" is not a tempo to play at


def test_a_tempo_word_over_its_metronome_mark_is_one_marking():
    tree, _d, _b = _write([_line("Slower.", 300, 168, bold=True),
                           _line(f"{NOTE} = 56", 300, 190, bold=True, unit="quarter")])
    (number, made), = _directions(tree)
    assert number == 2
    assert made.findtext("direction-type/words") == "Slower."
    assert made.findtext("direction-type/metronome/per-minute") == "56"


def test_a_line_set_directly_over_one_that_is_the_staff_s_is_the_staff_s_too():
    """A marking of three lines: the top one stands twelve spaces off."""
    tree, _d, _b = _write([_line("Child-like and", 320, 146), _line("innocent.", 320, 168),
                           _line("l.v", 320, 190)])
    assert sorted(d.findtext("direction-type/words") for _n, d in _directions(tree)) == [
        "Child-like and", "innocent.", "l.v"]
    assert {n for n, _d in _directions(tree)} == {2}


def test_a_line_far_from_every_staff_is_not_the_music_s_but_is_said():
    """The first real part's last two systems were not found, and eight texts
    over them were dropped without a word."""
    tree, doubts, block = _write([_line("Tam-tam", 320, 420)])
    assert _directions(tree) == []
    assert block["pages"][0]["not_written"] == 1
    (doubt,) = doubts
    assert doubt["resolved"] == "" and "'Tam-tam'" in doubt["detail"]


def test_a_publisher_s_number_and_a_shop_s_line_up_the_margin_are_not_doubts():
    """A bought copy carries who bought it on every page: four doubts of the
    first such part's list, none of them about the music."""
    margin = Printed("Order 0001 Some Band", (8.0, 100.0, 50.0, 420.0), 20.0)
    sold = [_line("ISMN 979-0-000-00000-0", 100, 420), _line("Order no. 12345", 100, 420), margin]
    _tree, doubts, block = _write(sold)
    assert doubts == [] and block["items"] == []


def test_a_text_over_a_bar_the_file_cannot_name_is_listed_and_not_written():
    """A text in the wrong bar is worse than none."""
    tree, doubts, block = _write([_line("l.v", 520, 190)], reading=_reading(named=False))
    assert _directions(tree) == []
    assert block["items"][0]["written"] is False and block["items"][0]["measure"] is None
    assert [d["resolved"] for d in doubts] == [""]
    assert doubts[0]["suggestions"] == ["write in 'l.v'"]


def test_what_front_matter_took_is_not_written_again():
    tree, _d, block = _write([_line("Grave", 120, 190, bold=True), _line("l.v", 520, 190)],
                             known=["Grave", "The Title"])
    assert [d.findtext("direction-type/words") for _n, d in _directions(tree)] == ["l.v"]
    assert [item["text"] for item in block["items"]] == ["l.v"]


def test_words_a_bar_already_says_are_not_said_twice():
    tree, _d, _b = _write([_line("l.v", 520, 190)])
    _tree, doubts, block = _write([_line("l.v", 520, 190)], tree=tree)
    assert len(_directions(tree)) == 1
    assert block["pages"][0]["already"] == 1 and doubts == []


def test_a_page_with_no_text_of_its_own_gets_nothing():
    tree = _file()
    doubts, block = staff_text.write(tree, [_span()], {1: _reading()}, {1: None})
    assert doubts == [] and _directions(tree) == []
    assert block["pages"][0]["source"] is None


def test_a_text_part_way_through_a_bar_goes_in_before_the_note_it_stands_at():
    tree, _d, _b = _write([_line("l.v", 420, 190)])        # over the third head of bar 2
    measure = tree.getroot().findall("part/measure")[1]
    tags = [child.tag for child in measure]
    assert tags == ["note", "note", "direction", "note", "note"]


def test_no_note_is_touched():
    before = [ET.tostring(n) for n in _file().getroot().iter("note")]
    tree, _d, _b = _write([_line("l.v", 520, 190), _line("Fast", 120, 190, bold=True)])
    assert [ET.tostring(n) for n in tree.getroot().iter("note")] == before


# ----------------------------------------------------------- rehearsal letters


def _letter(text):
    return ('<direction placement="above"><direction-type><rehearsal>' + text
            + "</rehearsal></direction-type></direction>")


def test_a_rehearsal_letter_the_file_has_in_another_bar_is_moved_and_said():
    """Read off the picture, B was two bars late on the first real part; the
    PDF's own text has the letter and where it stands."""
    tree = _file(extra={3: _letter("B")})
    tree, doubts, _b = _write([_line("B", 290, 190, bold=True, boxed=True)], tree=tree)
    (number, made), = _directions(tree)
    assert number == 2 and made.findtext("direction-type/rehearsal") == "B"
    assert any("'B' moved from bar 4 to bar 2" in d["detail"] for d in doubts)


def test_a_rehearsal_letter_the_page_s_text_does_not_have_is_taken_out_and_said():
    tree = _file(extra={3: _letter("Z")})
    tree, doubts, _b = _write([_line("A", 290, 190, bold=True, boxed=True)], tree=tree)
    assert [d.findtext("direction-type/rehearsal") for _n, d in _directions(tree)] == ["A"]
    assert any("'Z' taken out of bar 4" in d["detail"] for d in doubts)


def test_a_rehearsal_mark_the_page_s_text_frames_where_no_bar_is_known_is_not_taken_out():
    """Campaign round 13 (2026-12-09): 12 marks the PDF's drawing had put on
    their bars, on 8 pieces, were taken out here as "not printed", and every
    one was a framed line of the page's text that was not placed among its
    letters (R beside a tempo's words, boxed bar numbers).  Printed is
    printed: the mark stays where it is."""
    tree = _file(extra={3: _letter("Z")})
    tree, doubts, _b = _write([_line("A", 290, 190, bold=True, boxed=True),
                               _line("Z", 290, 5000, bold=True, boxed=True)], tree=tree)
    assert sorted(d.findtext("direction-type/rehearsal") for _n, d in _directions(tree)) == ["A", "Z"]
    assert not any("'Z' taken out" in d["detail"] for d in doubts)


def test_a_framed_instrument_name_taken_for_a_mark_is_still_taken_out():
    """The measurement of round 13 found one piece where a boxed "BD" (bass
    drum, an instrument change in a frame) had been taken for a mark by the
    drawing; the text takes it out as before.  Only a number, one capital or
    a doubled capital has the shape of a mark."""
    tree = _file(extra={3: _letter("BD")})
    tree, doubts, _b = _write([_line("A", 290, 190, bold=True, boxed=True),
                               _line("BD", 290, 5000, bold=True, boxed=True)], tree=tree)
    assert [d.findtext("direction-type/rehearsal") for _n, d in _directions(tree)] == ["A"]
    assert any("'BD' taken out of bar 4" in d["detail"] for d in doubts)
    assert [marks.shaped(t) for t in ("18", "R", "BB", "BD", "A2", "a")] == [
        True, True, True, False, False, False]


def test_a_boxed_instrument_is_a_change_of_instrument_and_not_a_mark():
    """2027-01-01: 29 boxed BD, SD, LC and A2 of one book of parts were written
    as rehearsal marks.  A2 was in the part's own list of instruments; A1 and
    A2 in one piece are marks."""
    tree, _d, _b = _write([_line("BD", 290, 190, boxed=True), _line("A2", 520, 190, boxed=True)],
                          known=["Timpani, BD, A2"])
    assert [d.find("direction-type/rehearsal") for _n, d in _directions(tree)] == [None, None]
    assert [(d.findtext("direction-type/words"), d.get("id").split("-")[-2]) for _n, d in _directions(tree)] == [
        ("BD", "instrument"), ("A2", "instrument")]
    tree, _d, _b = _write([_line("A1", 290, 190, boxed=True), _line("A2", 520, 190, boxed=True)])
    assert [d.findtext("direction-type/rehearsal") for _n, d in _directions(tree)] == ["A1", "A2"]


def test_a_number_in_a_circle_is_one_framed_text():
    span = {"text": "13", "font": "Times", "size": 12.0, "flags": 0, "bbox": (104.0, 103.0, 116.0, 117.0)}
    ring = (100.0, 100.0, 121.0, 121.0)
    [line] = staff_text.lines_of([span], 1.0, [], [ring])
    assert line.boxed and line.round
    line.mark = True
    assert staff_text.direction(line, "rehearsal", True).find("direction-type/rehearsal").get("enclosure") == "circle"


def test_rehearsal_letters_are_left_alone_where_the_page_s_text_carries_none():
    """They may be drawn and not set as text: what was read off the picture
    stands."""
    tree = _file(extra={3: _letter("B")})
    tree, _d, _b = _write([_line("l.v", 520, 190)], tree=tree)
    assert [n for n, d in _directions(tree) if d.find("direction-type/rehearsal") is not None] \
        == [4]


# ------------------------------------------------------------ lyrics and hiding


def test_a_row_of_words_under_the_staff_is_words_to_sing_and_is_not_written():
    sung = [_line(word, 120 + 180 * k, 285) for k, word in enumerate(
        ["Glo-", "ri-", "a", "in", "ex-"])]
    tree, doubts, block = _write(sung + [_line("l.v", 520, 190)])
    assert [d.findtext("direction-type/words") for _n, d in _directions(tree)] == ["l.v"]
    assert block["pages"][0]["lyrics"] >= 4
    assert any("words to sing" in d["detail"] for d in doubts)


def test_hiding_a_kind_takes_out_what_was_written_of_it_and_nothing_else():
    tree = _file(extra={0: _letter("A")})
    tree, _d, _b = _write([_line("l.v", 520, 190), _line("Fast", 320, 190, bold=True)],
                          tree=tree)
    ids = sorted(d.get("id") for _n, d in _directions(tree) if d.get("id"))
    assert [i.rsplit("-", 1)[0] for i in ids] == ["text-expression", "text-tempo"]
    staff_text.without(tree, ["expression"])
    left = [d for _n, d in _directions(tree)]
    assert len(left) == 2
    assert any(d.find("direction-type/rehearsal") is not None for d in left)
    assert not any("expression" in (d.get("id") or "") for d in left)


def test_what_an_engine_made_of_the_same_words_is_taken_out_and_said():
    """A second real part's file held "tamb. on Mb", read off the picture,
    in the bar where its own text has "tamb. on h/h"."""
    engine = ('<direction placement="above"><direction-type><words>tamb. on Mb</words>'
              "</direction-type></direction>")
    other = ('<direction placement="above"><direction-type><words>dolce</words>'
             "</direction-type></direction>")
    tree = _file(extra={1: engine + other})
    tree, doubts, block = _write([_line("tamb. on h/h", 320, 190)], tree=tree)
    words = [w.text for _n, d in _directions(tree) for w in d.iter("words")]
    assert sorted(words) == ["dolce", "tamb. on h/h"]
    assert block["items"][0]["instead_of"] == "tamb. on Mb"
    assert any("'tamb. on Mb' (now 'tamb. on h/h')" in d["detail"] for d in doubts)


def test_a_staff_s_name_left_of_its_first_bar_is_not_staff_text_and_is_no_doubt():
    """Sixteen engraved files each gained an open doubt for "Solo" or
    "Violin II" before the margin was looked at."""
    tree, doubts, block = _write([_line("Solo", 10, 228)], reading=_reading(named=False))
    assert doubts == [] and block["items"] == []


def test_a_file_whose_own_lines_are_not_the_reading_s_names_no_bar():
    """The second engine's file can hold the same bars dealt out differently
    over the lines; every bar after the first difference would be named
    wrongly, so none is and the text is listed."""
    tree = _file(extra={2: '<print new-system="yes"/>'})       # the file: two lines of two
    tree, doubts, block = _write([_line("l.v", 520, 190)], tree=tree)   # the reading: one of four
    assert _directions(tree) == []
    assert block["items"][0]["written"] is False
    assert [d["resolved"] for d in doubts] == [""]


def test_a_line_s_break_on_a_bar_put_in_at_its_head_is_still_the_line_s():
    """Two signs put in at lines' heads took the breaks with them, and seven
    words of the page were listed as over no known bar (2027-01-01)."""
    first, second = _reading(2), _reading(2, top=TOP + 300)
    tokens = [*first["tokens"].values(), *second["tokens"].values()]
    reading = {"tokens": {str(i): t for i, t in enumerate(tokens)}, "staves": 2, "systems": 2}
    tree = _file(5, extra={2: '<print new-system="yes"/>'})
    tree.getroot().find("part").findall("measure")[2].set("id", "not-read-1")
    _tree, _doubts, block = _write([_line("l.v", 320, 490)], tree=tree, bars=5, reading=reading)
    assert block["items"][0]["measure"] == 4


# ------------------------------------------------- words read off a picture


def test_words_read_surely_off_a_scan_are_written_and_the_page_says_so():
    tree, doubts, block = _write([_line("rit.", 320, 180, scanned=True)])
    ((bar, made),) = _directions(tree)
    assert bar == 2 and made.findtext("direction-type/words") == "rit."
    assert block["pages"][0]["source"] == "ocr" and block["pages"][0]["written"] == 1
    assert doubts[0]["resolved"] and "read off the original" in doubts[0]["detail"]


def test_words_not_read_surely_are_a_doubt_with_their_bar_and_are_not_written():
    tree, doubts, block = _write(
        [_line("Dark waters", 320, 180, scanned=True, unsure="not one of the words known here")])
    assert not _directions(tree)
    (item,) = block["items"]
    assert item["offered"] and not item["written"] and item["measure"] == 1
    assert block["pages"][0]["offered"] == 1
    (doubt,) = doubts
    assert doubt["kind"] == "staff-text" and not doubt["resolved"]
    assert doubt["suggestions"] == ["write in bar 2 'Dark waters'"]


def test_a_text_that_could_be_the_staff_over_it_or_the_one_under_is_offered():
    """Level with neither: plain words go to the nearer staff and a tempo to
    the one under it, and off a picture how bold a word is is not certain."""
    staves = [(200.0, 240.0), (340.0, 380.0)]
    line = _line("Presto", 320, 285, scanned=True)          # a tempo word, not bold
    staff_text.place([line], staves, [])
    assert line.unsure
    plain = _line("simile", 320, 285, scanned=True, plain_words=True)
    staff_text.place([plain], staves, [])
    assert not plain.unsure


def test_words_off_a_scan_that_the_bar_nearly_says_already_are_not_said_twice():
    said = ('<direction><direction-type><words>Allegro con bno</words></direction-type>'
            '</direction>')
    tree = _file(extra={1: said})
    _tree, _doubts, block = _write([_line("Allegro con brio", 320, 180, scanned=True)], tree)
    assert block["items"][0]["why"] == "already in the reading"


def test_a_scan_changes_no_rehearsal_letter():
    """A letter read off a picture is `marks.py`'s; only a page's own text may
    move one."""
    tree = _file(extra={1: _letter("B")})
    _write([_line("solo", 520, 180, scanned=True)], tree)
    assert [d.findtext("direction-type/rehearsal") for _b, d in _directions(tree)
            if d.find("direction-type/rehearsal") is not None] == ["B"]


def test_the_words_and_the_mark_under_them_are_one_marking_off_a_scan_too():
    """How bold a short line is cannot be told off a picture, and is not
    asked."""
    over = _line("Presto", 320, 160, bold=True, scanned=True)
    mark = _line(f"{NOTE} = 160", 320, 182, scanned=True, unit="quarter")
    (one,) = staff_text.stack([over, mark])
    assert one.under is mark
    over, mark = _line("Presto", 320, 160, bold=True), _line(f"{NOTE} = 160", 320, 182,
                                                             unit="quarter")
    assert len(staff_text.stack([over, mark])) == 2         # a PDF says, and is asked


def test_an_instrument_in_bold_type_is_no_tempo():
    """On a real part every name is as bold as "Presto", and 17 were tempi."""
    def kind(text):
        return staff_text.kind_of(staff_text.Printed(text, (0, 0, 50, 10), 10.0, bold=True), None, True)
    assert [kind(t) for t in ("Glockensp.", "Tub. Bells", "Bass Dr. (G.C.)", "Presto", "Scherzo")] == ["instrument"] * 3 + ["tempo"] * 2


def test_a_metronome_note_that_a_font_keeps_under_another_letter_is_the_note():
    found = staff_text.lines_of([{"text": "(Œ = 54)", "font": "MetTimes-Bold", "size": 10.0, "flags": 16, "bbox": (0, 0, 40, 12)}])
    assert [staff_text.shown(one) for one in found] == ["(♩ = 54)"]


def test_a_line_running_up_the_edge_of_the_page_is_not_the_music_s():
    """A shop prints its order number up the side of every page it sells."""
    upright, turned = SimpleNamespace(rotation=0), SimpleNamespace(rotation=90)
    assert staff_text.sideways({"dir": (0.0, -1.0)}, upright)
    assert not staff_text.sideways({"dir": (1.0, 0.0)}, upright)
    assert not staff_text.sideways({}, upright)
    assert not staff_text.sideways({"dir": (0.0, -1.0)}, turned)     # a page scanned on its side


def test_a_music_font_no_list_names_is_known_by_what_it_is_used_for():
    """A publisher's own font came out as 112 words such as "œœœ‹" on two parts (2027-01-01)."""
    signs = [{"text": "œœœ‹ œ>œœ‹", "font": "ABCDEF+Leonardo"}, {"text": "j", "font": "ABCDEF+Leonardo"}]
    words = [{"text": "(41) (57-58) 2", "font": "Times-Bold"}, {"text": "Cœur de bœuf", "font": "Garamond"},
             {"text": "\uf0cf\uf071\uf0cf\uf0cf\uf0cf\uf0cf\uf0cf\uf0cf", "font": "TT226t00"}]
    told = staff_text.named_as_music(signs + words)
    assert [staff_text._is_music(s["font"]) for s in told] == [True, True, False, False, False]


def test_small_print_at_the_foot_of_a_page_is_not_the_music_s():
    """A line of rights stood over bar 51 of three parts, and the lines beside
    it were asked about on each (2027-01-01)."""
    _tree, doubts, block = _write([
        _line("Copyright © 1987 A PUBLISHER, INC.", 300, BOTTOM + 42), _line("Audio Demo", 700, BOTTOM + 46, bold=True),
        _line("All Rights Administered by A PUBLISHER", 300, BOTTOM + 64), _line("Somewhere.com", 700, BOTTOM + 64, bold=True),
        _line("Choke", 610, BOTTOM + 12)])
    assert [item["text"] for item in block["items"] if item["written"]] == ["Choke"]
    (left,) = [d for d in doubts if "small print" in d["detail"]]
    assert left["resolved"] and "'Audio Demo'" in left["detail"] and "1 line(s)" in left["detail"]
    assert not [d for d in doubts if not d["resolved"]]


def test_the_same_line_at_the_same_place_on_two_pages_is_a_stamp():
    stamp = lambda page: _line("For use in the exam of June only.", 320, TOP - 42)  # noqa: E731
    other = _line("hold for the next player here", 320, TOP - 42)
    apart = staff_text.small_print({1: [stamp(1)], 2: [stamp(2), other]}, lambda page: [(TOP, BOTTOM)])
    assert [len(apart[1]), [line.text for line in apart[2]]] == [1, ["For use in the exam of June only."]]
