"""Uploads checked by their contents, scan pages as PNG, readings as SVG."""

import io
import re
from xml.etree import ElementTree as ET

import fitz
import pytest
from PIL import Image

from sheeets.server import render


def _pdf(pages=2):
    doc = fitz.open()
    for _ in range(pages):
        doc.new_page(width=595, height=842).insert_text((72, 72), "music")
    return doc.tobytes()


def test_a_text_file_renamed_pdf_is_refused_with_a_sentence():
    with pytest.raises(render.UnreadableUpload,
                       match="This file is not a PDF or an image Sheeets can read."):
        render.validate_upload(b"just some words, not a score", max_pages=300)


def test_an_empty_file_is_refused():
    with pytest.raises(render.UnreadableUpload):
        render.validate_upload(b"", max_pages=300)


def test_a_damaged_pdf_is_refused():
    with pytest.raises(render.UnreadableUpload, match="This PDF is damaged"):
        render.validate_upload(_pdf()[:200], max_pages=300)


def test_a_pdf_with_too_many_pages_is_refused():
    with pytest.raises(render.UnreadableUpload, match="This file has 3 pages; the limit is 2."):
        render.validate_upload(_pdf(3), max_pages=2)


def test_the_media_type_comes_from_the_contents():
    png = io.BytesIO()
    Image.new("L", (20, 20), 255).save(png, "PNG")
    jpeg = io.BytesIO()
    Image.new("L", (20, 20), 255).save(jpeg, "JPEG")
    assert render.validate_upload(_pdf(), max_pages=300) == "application/pdf"
    assert render.validate_upload(png.getvalue(), max_pages=300) == "image/png"
    assert render.validate_upload(jpeg.getvalue(), max_pages=300) == "image/jpeg"


def test_a_two_page_pdf_renders_each_page_at_the_asked_width(tmp_path):
    path = tmp_path / "scan.pdf"
    path.write_bytes(_pdf(2))
    assert render.scan_pages(path, "application/pdf") == 2
    image = Image.open(io.BytesIO(render.scan_page_png(path, "application/pdf", 2, width=800)))
    assert image.width == 800


def test_rendered_measures_carry_their_printed_number(tmp_path):
    pytest.importorskip("verovio")
    # Complete as the engines write it: Verovio draws nothing without a
    # part-list or note types, which the transcribe tests' helper leaves out.
    bar = "".join(f"<note><pitch><step>{s}</step><octave>4</octave></pitch><duration>4</duration>"
                  "<voice>1</voice><type>quarter</type></note>" for s in "CDEF")
    path = tmp_path / "score.musicxml"
    path.write_text(
        '<score-partwise><part-list><score-part id="P1"><part-name>Snare</part-name>'
        '</score-part></part-list><part id="P1"><measure number="1"><attributes>'
        "<divisions>4</divisions><time><beats>4</beats><beat-type>4</beat-type></time>"
        f"<clef><sign>G</sign><line>2</line></clef></attributes>{bar}</measure>"
        f'<measure number="2">{bar}</measure></part></score-partwise>', encoding="utf-8")
    svgs = render.score_pages_svg(path)
    assert svgs and 'data-n="2"' in "".join(svgs)


def test_a_long_reading_goes_onto_more_pages_instead_of_off_the_bottom(tmp_path):
    """A real crooked percussion scan's last two lines, bars 87 to 98, were
    drawn below the edge of the only page and could not be seen."""
    pytest.importorskip("verovio")
    bar = "".join(f"<note><pitch><step>{s}</step><octave>4</octave></pitch><duration>4</duration>"
                  "<voice>1</voice><type>quarter</type></note>" for s in "CDEF")
    measures = "".join(
        f'<measure number="{n}">'
        + ('<print new-system="yes"/>' if n > 1 and n % 4 == 1 else "")
        + ("<attributes><divisions>4</divisions><time><beats>4</beats><beat-type>4</beat-type>"
           "</time><clef><sign>G</sign><line>2</line></clef></attributes>" if n == 1 else "")
        + f"{bar}</measure>" for n in range(1, 121))
    path = tmp_path / "long.musicxml"
    path.write_text('<score-partwise><part-list><score-part id="P1"><part-name>Snare</part-name>'
                    f'</score-part></part-list><part id="P1">{measures}</part></score-partwise>',
                    encoding="utf-8")
    pages = render.score_pages_svg(path)
    assert len(pages) > 1
    assert sum(svg.count('class="measure"') for svg in pages) == 120


def _bars(n, every=None, first_break=1):
    bar = "".join(f"<note><pitch><step>{s}</step><octave>4</octave></pitch><duration>4</duration>"
                  "<voice>1</voice><type>quarter</type></note>" for s in "CDEF")
    return "".join(
        f'<measure number="{k}">'
        + ('<print new-system="yes"/>'
           if every and k > first_break and (k - first_break) % every == 0 else "")
        + ("<attributes><divisions>4</divisions><time><beats>4</beats><beat-type>4</beat-type>"
           "</time><clef><sign>G</sign><line>2</line></clef></attributes>" if k == 1 else "")
        + f"{bar}</measure>" for k in range(1, n + 1))


def _score(tmp_path, measures):
    path = tmp_path / "score.musicxml"
    path.write_text('<score-partwise><part-list><score-part id="P1"><part-name>Snare</part-name>'
                    f'</score-part></part-list><part id="P1">{measures}</part></score-partwise>',
                    encoding="utf-8")
    return path


def test_a_reading_without_line_breaks_still_wraps_onto_several_lines(tmp_path):
    """Copisteria writes no system breaks, and where they cannot be counted
    back in a page has none: a real percussion part's first page, 31 bars,
    was drawn as one line too cramped to read (2026-11-11), because the
    second page's breaks were there and the first page's were not."""
    pytest.importorskip("verovio")
    pages = render.score_pages_svg(_score(tmp_path, _bars(43, every=3, first_break=31)))
    assert sum(svg.count('class="system"') for svg in pages) > 4 + 3


def test_the_readings_own_line_breaks_are_kept(tmp_path):
    pytest.importorskip("verovio")
    pages = render.score_pages_svg(_score(tmp_path, _bars(24, every=3)))
    assert sum(svg.count('class="system"') for svg in pages) == 8


REST = ('<score-partwise><part-list><score-part id="P1"><part-name>P</part-name></score-part>'
        '</part-list><part id="P1"><measure number="1"><attributes><divisions>1</divisions>'
        '<time><beats>4</beats><beat-type>4</beat-type></time><clef><sign>G</sign><line>2</line>'
        '</clef><measure-style><multiple-rest>2</multiple-rest></measure-style></attributes>'
        '<direction placement="above"><direction-type><words>Grave</words></direction-type>'
        '</direction><direction placement="above"><direction-type><rehearsal>A</rehearsal>'
        '</direction-type></direction><note><rest measure="yes"/><duration>4</duration></note>'
        '</measure><measure number="2"><note><rest measure="yes"/><duration>4</duration></note>'
        '</measure><measure number="3"><note><rest measure="yes"/><duration>4</duration></note>'
        '</measure></part></score-partwise>')


def test_what_stands_over_a_multi_bar_rest_is_drawn():
    """Verovio 6.4.1 stops reading a bar at the `<attributes>` that says
    `<multiple-rest>`: a tempo, a rehearsal letter and a movement's heading in
    the first bar of a rest were not drawn at all.  Measured on a real part:
    a tempo word and a movement's heading over a two-bar rest, absent."""
    svg = render.draw_pages(REST)[0]
    assert "Grave" in svg and 'class="reh"' in svg and 'class="multiRest"' in svg


def test_everything_that_can_stand_over_a_multi_bar_rest_is_drawn_at_every_page_size():
    """Letters, tempos, words, dynamics and a sign of the form, in the pages
    the viewer asks for.  A letter reported missing was missing from a
    drawing made of the file as it is (`tools/verovio_pages.py`), not here."""
    from sheeets.server import viewer

    over = "".join(f'<direction placement="above"><direction-type>{kind}</direction-type></direction>'
                   for kind in ("<dynamics><mf/></dynamics>", "<segno/>",
                                "<words font-style='normal'>To Perc.</words>",
                                "<metronome><beat-unit>quarter</beat-unit><per-minute>152</per-minute>"
                                "</metronome>"))
    file = REST.replace('<direction placement="above"><direction-type><rehearsal>', over
                        + '<direction placement="above"><direction-type><rehearsal>', 1)
    for width, height in viewer.PROFILES.values():
        drawn = "".join(render.draw_pages(file, width, height))
        assert "To Perc." in drawn and "Grave" in drawn and "152" in drawn
        for kind in ("reh", "dynam", "repeatMark", "tempo", "multiRest"):
            assert f'class="{kind}' in drawn, kind


def test_a_letter_inside_a_multi_bar_rest_breaks_the_rest_where_it_stands():
    """Moved one bar on in the editor, a letter over a four-bar rest was not
    on the page at all: the bars inside such a rest are not drawn."""
    letter = re.search(r"<direction placement=\"above\"><direction-type><rehearsal>.*?</direction>",
                       REST).group(0)
    empty = '<measure number="{n}"><note><rest measure="yes"/><duration>4</duration></note></measure>'
    file = REST.replace(letter, "").replace("<multiple-rest>2", "<multiple-rest>5").replace(
        "</measure></part>", "</measure>" + empty.format(n=4) + empty.format(n=5) + "</part>")
    assert render.for_verovio(file).count("<multiple-rest>") == 1
    inside = file.replace('<measure number="3">', '<measure number="3">' + letter)
    said = [n.text for n in ET.fromstring(render.for_verovio(inside)).iter("multiple-rest")]
    assert said == ["2", "3"]
    drawn = render.draw_pages(inside)[0]
    assert len(re.findall(r'class="multiRest[ "]', drawn)) == 2 and 'class="reh' in drawn
    # a bar with a fermata stands alone, and so does what is left before it
    held = file.replace('<measure number="2"><note><rest measure="yes"/><duration>4</duration>',
                        '<measure number="2"><note><rest measure="yes"/><duration>4</duration>'
                        '<notations><fermata/></notations>')
    held = held.replace("<note><rest", '<note print-object="no"><rest')
    copy = ET.fromstring(render.for_verovio(held))
    said = [n.text for n in copy.iter("multiple-rest")]
    assert [n.get("print-object") for n in copy.iter("note")] == [None, None, "no", "no", "no"]
    assert said == ["3"] and 'class="fermata' in render.draw_pages(held)[0]


def test_a_short_text_does_not_fall_past_the_longer_ones_it_stands_on():
    """Over a two-bar rest "Grave", printed on top of four lines, was drawn
    under them beside the figure: Verovio sets each text down as far as it
    will go.  The file has them from the staff upwards."""
    words = "".join(f'<direction placement="above"><direction-type><words font-style="normal">{text}'
                    "</words></direction-type></direction>" for text in ("medium hard mallets.",
                                                                         "Wind sounds/Emptiness.", "Grave"))
    file = re.sub(r"<direction .*</direction>", words, REST)
    heights = {}
    for node in ET.fromstring(render.draw_pages(file)[0]).iter(f"{render._SVG}g"):
        if node.get("class") == "dir":
            heights["".join(node.itertext()).strip()] = float(next(node.iter(f"{render._SVG}text")).get("y"))
    assert heights["Grave"] < heights["Wind sounds/Emptiness."] < heights["medium hard mallets."]
    assert "Grave</words>" in file


def test_a_file_with_no_multi_bar_rest_is_given_to_the_engraver_as_it_is():
    plain = REST.replace("<measure-style><multiple-rest>2</multiple-rest></measure-style>", "")
    assert render.rests_last(plain) is plain
    # a rest stated beside a time and a clef is set apart from them, so that
    # they are read as well
    bare = REST.split("<direction", 1)[0] + "<note>" + REST.split("<note>", 1)[1]
    moved = render.rests_last(bare)
    assert moved.count("<attributes>") == 2 and "<multiple-rest>2" in moved


def _marked(*kinds):
    made = "".join(f"<direction-type>{kind}</direction-type>" for kind in kinds)
    return ('<score-partwise><part id="P1"><measure number="1"><direction placement="above">'
            + made + "</direction><note><rest/><duration>4</duration></note></measure></part>"
            "</score-partwise>")


METRONOME = "<metronome><beat-unit>quarter</beat-unit><per-minute>34</per-minute></metronome>"


def test_words_round_a_metronome_mark_are_drawn_in_their_order_with_a_space():
    """Verovio 6.4.1 draws a direction's words first and its metronome mark
    after them whatever their order, with nothing between: "c. (note) = 34
    (in 8)" came out "c.(in 8)(note) = 34".  The copy that is drawn says a
    mark with words after it as words; the file keeps its `<metronome>`."""
    file = _marked("<words>c.</words>", METRONOME, "<words>(in 8)</words>")
    drawn = ET.fromstring(render.for_verovio(file))
    assert drawn.find(".//metronome") is None
    assert [w.text for w in drawn.iter("words")] == ["c. \u2669 = 34 (in 8)"]
    assert "<metronome>" in file


def test_words_before_a_metronome_mark_keep_their_mark_and_gain_a_space():
    drawn = ET.fromstring(render.for_verovio(_marked("<words>Allegro</words>", METRONOME)))
    assert drawn.find(".//metronome") is not None
    assert [w.text for w in drawn.iter("words")] == ["Allegro "]


def test_a_metronome_mark_printed_under_other_words_is_drawn_under_them():
    """Verovio stacks tempos outside every other text, so "Allegro" over "Con
    Fuoco (note) = 130" came out the other way round, and a third movement's
    mark over the movement's own heading."""
    def said(*kinds):
        return ('<direction placement="above">' + "".join(f"<direction-type>{k}</direction-type>"
                                                          for k in kinds) + "</direction>")
    over = said("<words>Allegro</words>")
    for lower in (said("<words>Con Fuoco</words>", METRONOME), said(METRONOME)):
        file = re.sub(r"<direction .*</direction>", lower + over, REST)
        heights = {}
        for node in ET.fromstring(render.draw_pages(file)[0]).iter(f"{render._SVG}g"):
            if (node.get("class") or "").split()[:1] in (["dir"], ["tempo"]):
                text = "".join("".join(node.itertext()).split())
                heights["34" in text] = float(next(node.iter(f"{render._SVG}text")).get("y"))
        assert heights[False] < heights[True]
    # at another place of the bar it is a metronome mark as before
    apart = file.replace(over, "").replace("</measure>", over + "</measure>", 1)
    assert "<metronome" in render.for_verovio(apart)


def test_a_metronome_mark_alone_is_given_to_the_engraver_as_it_is():
    alone = _marked(METRONOME)
    assert render.for_verovio(alone) is alone


def _percussion(*bars, parts=1):
    """Bars of (staff lines stated or None, the notes' displayed pitch)."""
    made = ""
    for k, (lines, pitch) in enumerate(bars):
        attributes = ""
        if k == 0:
            attributes += ("<divisions>1</divisions><time><beats>4</beats><beat-type>4</beat-type>"
                           "</time>")
        if k == 0 or lines:
            attributes += "<clef><sign>percussion</sign><line>2</line></clef>"
        if lines:
            attributes += f"<staff-details><staff-lines>{lines}</staff-lines></staff-details>"
        note = ("<note><rest measure='yes'/><duration>4</duration></note>" if pitch is None else
                f"<note><unpitched><display-step>{pitch[0]}</display-step><display-octave>{pitch[1]}"
                "</display-octave></unpitched><duration>4</duration><type>whole</type></note>")
        made += (f"<measure number='{k + 1}'>"
                 + (f"<attributes>{attributes}</attributes>" if attributes else "") + note + "</measure>")
    names = [f"P{p + 1}" for p in range(parts)]
    return ("<score-partwise><part-list>"
            + "".join(f"<score-part id='{n}'><part-name/></score-part>" for n in names) + "</part-list>"
            + "".join(f"<part id='{n}'>{made if k == 0 else made_plain(len(bars))}</part>"
                      for k, n in enumerate(names)) + "</score-partwise>")


def made_plain(count):
    return "".join(
        f"<measure number='{k + 1}'>"
        + ("<attributes><divisions>1</divisions><time><beats>4</beats><beat-type>4</beat-type></time>"
           "<clef><sign>G</sign><line>2</line></clef></attributes>" if k == 0 else "")
        + "<note><rest measure='yes'/><duration>4</duration></note></measure>" for k in range(count))


def _staves(svg):
    """Per measure, per staff: the heights of the staff's own lines."""
    out = []
    for measure in ET.fromstring(svg).iter(f"{render._SVG}g"):
        if measure.get("class") == "measure":
            out.append([[render._line(p)[1] for p in staff.findall(f"{render._SVG}path")]
                        for staff in measure if (staff.get("class") or "") == "staff"])
    return out


CHANGES = _percussion((None, "F4"), (1, "E4"), (None, None), (5, "F4"))


def test_a_staff_that_changes_to_one_line_is_drawn_on_one_line_there_and_on_five_after():
    """Verovio 6.4.1 gives every bar of a part the number of lines its first
    bar has.  The first part an owner proofread changes nine times, inside a
    line as well as between lines, and was drawn on five lines throughout."""
    bars = _staves(render.draw_pages(CHANGES)[0])
    assert [len(bar[0]) for bar in bars] == [5, 1, 1, 5]
    assert bars[1][0] == [bars[0][0][2]]            # the middle line runs on


def test_the_notes_of_a_one_line_bar_stand_on_its_line_and_the_barlines_are_short():
    svg = render.draw_pages(CHANGES)[0]
    root = ET.fromstring(svg)
    measures = [g for g in root.iter(f"{render._SVG}g") if g.get("class") == "measure"]
    line = _staves(svg)[1][0][0]
    head = next(g for g in measures[1].iter(f"{render._SVG}g") if g.get("class") == "notehead")
    assert f",{line:g}" in next(head.iter(f"{render._SVG}use")).get("transform").replace(" ", "").split(
        ")")[0] + ")"
    highs = []
    for measure in measures:
        barline = next(g for g in measure.iter(f"{render._SVG}g") if g.get("class") == "barLine")
        at = render._line(next(barline.iter(f"{render._SVG}path")))
        highs.append(abs(at[3] - at[1]))
    assert highs[1] == highs[2] == pytest.approx(highs[0] / 2, abs=15)


def test_the_height_of_a_bar_for_a_marking_is_the_same_on_one_line_as_on_five():
    from sheeets.server import viewer

    tree = viewer.with_bar_ids(ET.ElementTree(ET.fromstring(CHANGES)))
    pages = render.draw_pages(ET.tostring(tree.getroot(), encoding="unicode"))
    boxes = viewer.index_of(pages, tree)["boxes"]
    assert [b[1] for b in boxes] == [0, 1, 2, 3]
    assert {tuple(b[5:]) for b in boxes} == {tuple(boxes[0][5:])}


def test_only_the_staff_that_changes_loses_its_lines_in_a_score():
    bars = _staves(render.draw_pages(_percussion((None, "F4"), (1, "E4"), parts=2))[0])
    assert [[len(staff) for staff in bar] for bar in bars] == [[5, 5], [1, 5]]


def test_a_file_whose_staves_never_change_their_lines_is_drawn_as_it_is():
    always = _percussion((1, "E4"), (None, "E4"))
    assert render.five_for_one(always) == (always, {})
    assert [len(b[0]) for b in _staves(render.draw_pages(always)[0])] == [1, 1]
    five = _percussion((5, "F4"), (None, "F4"))
    assert render.five_for_one(five) == (five, {})


def test_a_sign_that_repeats_four_bars_is_said_in_words_and_a_one_bar_sign_is_left():
    """The engraver drew the owner's four-bar sign as three empty bars and a
    one-bar sign, which is other music (2026-12-02)."""
    from xml.etree import ElementTree as ET

    from sheeets.server import render

    def music(count):
        sign = lambda inner: ("<attributes><measure-style>" + inner  # noqa: E731
                              + "</measure-style></attributes>")
        bars = [sign(f'<measure-repeat type="start">{count}</measure-repeat>'), "", "", "",
                sign('<measure-repeat type="stop"/>')]
        return ("<score-partwise><part-list/><part id='P1'>"
                + "".join(f"<measure number='{n}'>{b}</measure>" for n, b in enumerate(bars, 1))
                + "</part></score-partwise>")

    four = ET.fromstring(render.for_verovio(music(4)))
    assert [w.text for w in four.find("part/measure").iter("words")] == ["Repeat the last 4 bars"]
    assert not list(four.iter("measure-repeat"))
    assert len(list(ET.fromstring(render.for_verovio(music(1))).iter("measure-repeat"))) == 2


def _again(count=4, inside=("", "", "", "C"), breaks=()):
    """Four bars, then a sign that repeats `count` over the next four."""
    note = lambda step: (f"<note><pitch><step>{step}</step><octave>5</octave></pitch>"  # noqa: E731
                         "<duration>4</duration><type>whole</type></note>")
    style = lambda inner: f"<attributes><measure-style>{inner}</measure-style></attributes>"  # noqa: E731
    bars = [note(s) for s in "FGAC"]
    bars += [note(s) if s else "<forward><duration>4</duration></forward>" for s in inside]
    bars.append(note("D"))
    bars[0] = ("<attributes><divisions>1</divisions><time><beats>4</beats><beat-type>4</beat-type>"
               "</time><clef><sign>G</sign><line>2</line></clef></attributes>") + bars[0]
    bars[4] = style(f'<measure-repeat type="start" slashes="{count}">{count}</measure-repeat>') + bars[4]
    bars[8] = style('<measure-repeat type="stop"/>') + bars[8]
    return ("<score-partwise><part-list><score-part id='P1'><part-name/></score-part></part-list>"
            "<part id='P1'>" + "".join(
                f"<measure number='{n}'>{'<print new-system=%syes%s/>' % (chr(34), chr(34)) if n in breaks else ''}{b}</measure>"
                for n, b in enumerate(bars, 1)) + "</part></score-partwise>")


def _measures(svg):
    return [m for m in ET.fromstring(svg).iter("{http://www.w3.org/2000/svg}g")
            if (m.get("class") or "") == "measure"]


def _drawn_notes(measure):
    return sum(1 for g in measure.iter() if g.get("class") == "note")


def test_a_sign_that_repeats_four_bars_is_drawn_in_the_middle_of_four_empty_bars():
    """As the owner's part prints bars 288-291: one sign, a 4 over it, and no
    notes, though the file holds the first engine's copy of the last bar."""
    svg = render.draw_pages(_again())[0]
    assert "Repeat the last" not in svg
    bars = _measures(svg)
    assert [_drawn_notes(m) for m in bars] == [1, 1, 1, 1, 0, 0, 0, 0, 1]
    signs = [[g for g in m.iter() if g.get("class") == "multiRpt"] for m in bars]
    assert [len(s) for s in signs] == [0, 0, 0, 0, 0, 1, 0, 0, 0]
    assert len(signs[5][0]) == 2                     # the sign and its number
    # two bars' sign, twice over the same four bars
    twice = _measures(render.draw_pages(_again(2, ("", "", "", "")))[0])
    assert [sum(g.get("class") == "multiRpt" for g in m.iter()) for m in twice] == [
        0, 0, 0, 0, 1, 0, 1, 0, 0]


def test_a_repeat_whose_bars_hold_other_music_hides_none_of_it():
    svg = render.draw_pages(_again(inside=("", "", "", "E")))[0]
    assert "multiRpt" not in svg and "Repeat the last 4 bars" in svg.replace("\u00a0", " ")
    assert _drawn_notes(_measures(svg)[7]) == 1


def test_a_line_that_would_begin_inside_a_repeat_begins_at_the_repeat_instead():
    """It was said in words; the owner, 2026-12-13: "Having repeats like this
    cross to a new line should not be allowed"."""
    svg = render.draw_pages(_again(breaks=(7,)), options={"breaks": "line"})[0]
    assert "multiRpt" in svg and "Repeat the last 4 bars" not in svg.replace("\u00a0", " ")


def test_the_dashed_line_after_a_rit_is_drawn_and_one_over_a_rest_leaves_the_rest_whole():
    line = '<direction-type><dashes type="{}" number="1"/></direction-type>'
    words = re.search(r"<words[^>]*>Grave</words></direction-type>", REST).group(0)
    end = '<direction placement="above" id="text-tempo-9">' + line.format("stop") + "</direction>"
    file = REST.replace(words, words + line.format("start"), 1).replace(
        '<measure number="3">', '<measure number="3">' + end)
    svg = render.draw_pages(file)[0]
    def dashes(drawn):
        return drawn[drawn.index('class="dir"'):drawn.index('class="reh"')].count("<rect")

    assert "Grave" in svg and dashes(svg) and not dashes(render.draw_pages(REST)[0])
    assert render.for_verovio(file).count("<multiple-rest>") == 1


def test_a_dashed_line_with_no_room_does_not_push_its_words_into_the_next_bars():
    """"poco rall." over one bar of rest was drawn through the new tempo after it."""
    words = ('<direction placement="above"><direction-type><words>{}</words></direction-type>{}'
             '</direction>')
    line = '<direction-type><dashes type="{}" number="1"/></direction-type>'
    bar = '<note><rest measure="yes"/><duration>4</duration></note>'
    file = ('<score-partwise version="4.0"><part-list><score-part id="P1"><part-name/></score-part>'
            '</part-list><part id="P1"><measure number="1"><attributes><divisions>1</divisions><time>'
            "<beats>4</beats><beat-type>4</beat-type></time></attributes>"
            + words.format("molto rallentando", line.format("start")) + bar
            + '<direction placement="above">' + line.format("stop") + "</direction></measure>"
            '<measure number="2">' + words.format("Meno mosso", "") + bar + "</measure>"
            '<measure number="3">' + bar + "</measure></part></score-partwise>")

    def heights(svg):
        return [int(y) for y in re.findall(r'class="dir">\s*<text x="\d+" y="(\d+)"', svg)]

    drawn, plain = render.draw_pages(file)[0], render.draw_pages(
        file.replace(line.format("start"), ""))[0]
    assert "<rect" not in drawn[drawn.index('class="dir"'):]
    assert len(heights(drawn)) == 2 and heights(drawn) == heights(plain)


def test_a_multi_bar_rest_stands_on_every_staff_of_an_instrument():
    """Verovio writes it on the first staff and leaves a piano's left hand blank."""
    from sheeets import blank, edits
    def drawn(clefs):
        tree = blank.piece({"instruments": [{"name": "Marimba", "clefs": clefs}], "bars": 8})
        edits.apply(tree, {"op": "multi-rest", "measure": 0, "to_measure": 7})
        return render.draw_pages(ET.tostring(tree.getroot(), encoding="unicode"))[0]
    page = drawn(["treble", "bass"])
    assert page.count('class="multiRest') == 2 * drawn(["treble"]).count('class="multiRest') > 0
    ids = re.findall(r' id="([^"]+)"', page)
    assert len(set(ids)) == len(ids)


def test_a_rolled_cue_note_is_drawn_with_its_strokes():
    """Verovio 6.4.1 draws no tremolo strokes on a note it draws small: a real
    part's rolled cue (an eighth tied to a quarter, two and three strokes)
    came out as plain cue notes, though the file had the rolls."""
    pytest.importorskip("verovio")
    rolled = ('<note><pitch><step>C</step><octave>5</octave></pitch><cue/><duration>{d}</duration>'
              '<voice>1</voice><type>{t}</type><stem>down</stem><notations><ornaments>'
              '<tremolo type="single">{n}</tremolo></ornaments></notations></note>')
    bar = rolled.format(d=8, t="half", n=3) + rolled.format(d=8, t="half", n=2)
    pages = render.draw_pages(_score_text(_one_bar(bar)))
    marks = re.findall(r'<path d="([^"]+)"[^>]*class="stemMod"', "".join(pages))
    assert len(marks) == 2 and [m.count("z") for m in marks] == [3, 2]


def test_a_full_size_roll_is_left_to_verovio():
    pytest.importorskip("verovio")
    bar = ('<note><pitch><step>C</step><octave>5</octave></pitch><duration>8</duration><voice>1</voice>'
           '<type>half</type><stem>down</stem><notations><ornaments><tremolo type="single">3</tremolo>'
           '</ornaments></notations></note>') * 2
    svg = "".join(render.draw_pages(_score_text(_one_bar(bar))))
    assert 'class="stemMod"' not in svg and "#E222" in svg


def _heads_drawn(head, kind="quarter", beats=1):
    """The editor's notehead written on one note of a bar of four, the file
    that comes out, and that note's head as it is drawn: the parts of its
    `g class="notehead"` and the note's stem."""
    from sheeets import edits
    note = ('<note id="n{k}"><unpitched><display-step>C</display-step><display-octave>5</display-octave>'
            '</unpitched><duration>{d}</duration><voice>1</voice><type>{t}</type></note>')
    bar = (note.format(k=0, d=4 * beats, t=kind) + "".join(
        note.format(k=k, d=4, t="quarter") for k in range(1, 5 - beats)))
    tree = ET.ElementTree(ET.fromstring(_score_text(_one_bar(bar).replace(
        "<sign>G</sign><line>2</line>", "<sign>percussion</sign>"))))
    edits.apply(tree, {"op": "head", "part": "P1", "measure": 0, "notes": [0], "head": head})
    written = ET.tostring(tree.getroot(), encoding="unicode")
    svg = render.draw_pages(written)[0]
    root = ET.fromstring(svg)
    g = next(e for e in root.iter("{http://www.w3.org/2000/svg}g") if e.get("id") == "n0")
    shape = next(e for e in g.iter("{http://www.w3.org/2000/svg}g") if e.get("class") == "notehead")
    stem = next((e for e in g.iter("{http://www.w3.org/2000/svg}g") if e.get("class") == "stem"), None)
    return written, list(shape), stem


def _corners(path):
    """The corners of a drawn head's outline, in the font's units (y up), and
    where it is placed on the page."""
    numbers = [float(n) for n in re.findall(r"-?[\d.]+", path.get("d"))]
    points = list(zip(numbers[0::2], numbers[1::2]))
    place = re.search(r"translate\(([-\d.]+)[ ,]+([-\d.]+)\)\s*scale\(([-\d.]+)", path.get("transform"))
    return points, tuple(float(v) for v in place.groups())


@pytest.mark.parametrize("head, up", [("triangle", True), ("inverted triangle", False)])
def test_a_triangle_notehead_from_the_editor_is_drawn_as_a_triangle_pointing_its_way(head, up):
    """The owner: "the triangle note heads don't work at all: upwards triangle
    does nothing, and downwards sets slash notehead instead."  The file was
    right both times; Verovio 6.4.1 reads `triangle` as a head shape it never
    draws (an ordinary head), reads `inverted triangle` as a slash, and its
    fonts have no triangle at all.  So the head is drawn here."""
    pytest.importorskip("verovio")
    written, parts, stem = _heads_drawn(head)
    assert f"<notehead>{head}</notehead>" in written
    hrefs = [p.get("{http://www.w3.org/1999/xlink}href") or "" for p in parts]
    assert not any(h.startswith(("#E0A4", "#E101", "#E102", "#E103")) for h in hrefs)
    outline = [p for p in parts if p.tag.endswith("path")]
    assert len(outline) == 1
    points, (x, y, scale) = _corners(outline[0])
    ys = sorted({py for _, py in points[:3]})
    assert len(points[:3]) == 3 and len(ys) == 2
    tip = next(py for _, py in points[:3] if [q for _, q in points[:3]].count(py) == 1)
    assert (tip == max(ys)) is up                          # the font's y runs upwards
    # The stem starts on the triangle's flat side, where the head is widest.
    numbers = [float(n) for n in re.findall(r"-?[\d.]+", stem.find("{http://www.w3.org/2000/svg}path").get("d"))]
    base = y - scale * (min(ys) if up else max(ys))
    assert min(abs(numbers[1] - base), abs(numbers[3] - base)) < 1


@pytest.mark.parametrize("kind, beats", [("half", 2), ("whole", 4)])
def test_a_triangle_on_a_half_or_whole_note_is_drawn_hollow(kind, beats):
    pytest.importorskip("verovio")
    _, parts, _ = _heads_drawn("triangle", kind, beats)
    outline = [p for p in parts if p.tag.endswith("path")]
    points, _ = _corners(outline[0])
    assert len(outline) == 1 and len(points) == 6           # an inside to the outside
    assert "evenodd" in (outline[0].get("style") or "")


def test_a_square_notehead_from_the_editor_is_drawn_square():
    """Verovio 6.4.1 reads `square` and draws an ordinary head; its music font
    has the square, so that character is drawn in its place."""
    pytest.importorskip("verovio")
    written, parts, _ = _heads_drawn("square")
    assert "<notehead>square</notehead>" in written
    assert not any((p.get("{http://www.w3.org/1999/xlink}href") or "").startswith("#E0A4") for p in parts)
    outline = [p for p in parts if p.tag.endswith("path")]
    assert len(outline) == 1 and outline[0].get("d") == render._glyph("E0B9")[0]


def _ringed(notes):
    """The page of a bar of notes, each (step, octave, head, stem, more), and
    its notes by id as (head's x, its scale, ring's middle, ring's reach)."""
    svgns = "{http://www.w3.org/2000/svg}"
    text = "".join(
        f'<note id="n{k}">{"<chord/>" if "chord" in more else ""}<pitch><step>{step}</step><octave>{octave}</octave></pitch>'
        f'<duration>{6 if "dot" in more else 4}</duration><voice>1</voice><type>quarter</type>{"<dot/>" if "dot" in more else ""}'
        f'{"<accidental>natural</accidental>" if "sign" in more else ""}<stem>{stem}</stem><notehead>{head}</notehead></note>'
        for k, (step, octave, head, stem, *more) in enumerate(notes))
    root = ET.fromstring(render.draw_pages(_score_text(_one_bar(text)))[0])
    out = {}
    for note in root.iter(f"{svgns}g"):
        if note.get("class") == "note":
            head = next(g for g in note if g.get("class") == "notehead")
            black, *ring = list(head)
            x, _y, scale = (float(v) for v in render._PLACED.search(black.get("transform")).groups())
            if ring:
                points, (middle, _, size) = _corners(ring[0])
                out[note.get("id")] = (x, scale, middle, max(px for px, _ in points) * size)
            else:
                out[note.get("id")] = (x, scale, None, None)
    return root, out


@pytest.mark.parametrize("stem", ["up", "down"])
def test_a_ringed_head_is_an_ordinary_head_in_a_ring_that_stands_against_its_stem(stem):
    """Measured on two printed drum parts: a true circle 1.56 spaces wide, the
    black head in its middle, the stem tangent on the ring's outside and not
    going in to the head.  Verovio draws `circled` as an ordinary head."""
    pytest.importorskip("verovio")
    root, drawn = _ringed([("C", 5, "circled", stem), ("C", 5, "normal", stem)])
    x, scale, middle, reach = drawn["n0"]
    assert 2 * reach == pytest.approx(1.56 * 250 * scale, rel=0.01)
    assert middle == pytest.approx(x + 314 / 2 * scale, abs=0.5)
    path = next(g for g in root.iter("{http://www.w3.org/2000/svg}g") if g.get("class") == "stem")[0]
    at = render._line(path)[0]
    half = float(path.get("stroke-width") or 18) / 2
    assert (middle + reach if stem == "up" else middle - reach) == pytest.approx(at + (half if stem == "up" else -half), abs=3)
    assert drawn["n1"][2] is None


def test_the_rings_of_a_chord_stand_against_its_one_stem():
    pytest.importorskip("verovio")
    _, drawn = _ringed([("F", 4, "normal", "up"), ("C", 5, "circled", "up", "chord"), ("G", 5, "circled", "up", "chord")])
    assert drawn["n0"][2] is None
    assert drawn["n1"][2] == drawn["n2"][2] and drawn["n1"][0] < drawn["n0"][0]


def test_the_dot_and_the_sign_beside_a_ringed_head_make_room_for_the_ring():
    pytest.importorskip("verovio")
    svgns = "{http://www.w3.org/2000/svg}"
    for stem in ("up", "down"):
        root, drawn = _ringed([("C", 5, "circled", stem, "dot", "sign"), ("C", 5, "normal", stem)])
        _x, scale, middle, reach = drawn["n0"]
        dot = next(e for g in root.iter(f"{svgns}g") if g.get("class") == "dots" for e in g)
        sign = next(e for g in root.iter(f"{svgns}g") if g.get("class") == "accid" for e in g)
        assert float(dot.get("cx")) - float(dot.get("rx")) > middle + reach
        left = float(render._PLACED.search(sign.get("transform"))[1])
        assert left + 158 * scale < middle - reach + 3             # Leipzig's natural is 158 wide


@pytest.mark.parametrize("head, code", [("normal", "E0A4"), ("x", "E0A9"), ("circle-x", "E0B3"),
                                        ("cross", "E0AF"), ("diamond", "E0DB"), ("slash", "E101")])
def test_the_other_noteheads_of_the_editor_are_left_to_verovio(head, code):
    pytest.importorskip("verovio")
    _, parts, _ = _heads_drawn(head)
    assert [(p.get("{http://www.w3.org/1999/xlink}href") or "")[:5] for p in parts] == [f"#{code}"]


def _score_text(measures):
    return ('<score-partwise><part-list><score-part id="P1"><part-name>Snare</part-name>'
            f'</score-part></part-list><part id="P1">{measures}</part></score-partwise>')


def _one_bar(notes):
    return ('<measure number="1"><attributes><divisions>4</divisions><time><beats>4</beats>'
            f'<beat-type>4</beat-type></time><clef><sign>G</sign><line>2</line></clef></attributes>{notes}</measure>')


def test_a_note_that_sounds_sharp_with_no_sign_of_its_own_is_drawn_with_one():
    """A real part's bar had an E made sharp by the reading with no
    `<accidental>`: drawn as a plain E, it looked like the page and played
    E sharp, and the owner took the doubts' drawings, which printed the sign,
    for the wrong ones."""
    sharp = ('<note><pitch><step>E</step><alter>1</alter><octave>5</octave></pitch><duration>4</duration>'
             '<voice>1</voice><type>quarter</type></note>')
    plain = sharp.replace("<alter>1</alter>", "")
    drawn = render.for_verovio(_score_text(_one_bar(sharp + sharp + plain + plain)))
    signs = [n.findtext("accidental") for n in ET.fromstring(drawn).iter("note")]
    assert signs == ["sharp", None, "natural", None]


def test_a_file_with_every_sign_printed_is_drawn_as_it_is():
    music = _score_text(_one_bar('<note><pitch><step>F</step><alter>1</alter><octave>5</octave></pitch>'
                                 '<duration>16</duration><voice>1</voice><type>whole</type>'
                                 '<accidental>sharp</accidental></note>'))
    assert render.for_verovio(music) == music


# --------------------------------------------- a dynamic at a hairpin's start

_SVG_NS = "{http://www.w3.org/2000/svg}"
_SPACE = 180            # a space of the staff on every page drawn here


def _font_boxes():
    import os

    import verovio
    path = os.path.join(os.path.dirname(verovio.__file__), "data", "Leipzig.xml")
    return {g.get("c"): [float(g.get(k)) for k in ("x", "y", "w", "h")] for g in ET.parse(path).iter("g")}


def _inked(svg):
    """Where each dynamic and hairpin is inked, [left, top, right, bottom]:
    a dynamic from its characters' boxes in the music font, a hairpin from its
    own lines and circle.  Not from Verovio's boxes, which the fix uses."""
    glyphs = _font_boxes()
    place = re.compile(r"translate\(\s*(-?[\d.]+)[ ,]+(-?[\d.]+)\s*\)(?:\s*scale\(\s*(-?[\d.]+))?")
    dynamics, hairpins = [], []
    for g in ET.fromstring(svg).iter(f"{_SVG_NS}g"):
        kinds = (g.get("class") or "").split()
        if "dynam" in kinds:
            shift = float(place.search(g.get("transform")).group(1)) if g.get("transform") else 0.0
            xs, ys = [], []
            for use in g.iter(f"{_SVG_NS}use"):
                code = (use.get("{http://www.w3.org/1999/xlink}href") or use.get("href"))[1:5]
                x, y, scale = (float(v) for v in place.search(use.get("transform")).groups())
                gx, gy, gw, gh = glyphs[code]
                xs += [x + gx * scale + shift, x + (gx + gw) * scale + shift]
                ys += [y - (gy + gh) * scale, y - gy * scale]
            dynamics.append([min(xs), min(ys), max(xs), max(ys)])
        elif "hairpin" in kinds:
            points = [(float(a), float(b)) for line in g.iter(f"{_SVG_NS}polyline")
                      for a, b in re.findall(r"(-?[\d.]+),(-?[\d.]+)", line.get("points"))]
            for ring in g.iter(f"{_SVG_NS}ellipse"):
                cx, cy, rx = (float(ring.get(k)) for k in ("cx", "cy", "rx"))
                points += [(cx - rx, cy), (cx + rx, cy)]
            hairpins.append([min(p[0] for p in points), min(p[1] for p in points),
                             max(p[0] for p in points), max(p[1] for p in points)])
    return dynamics, hairpins


def _gaps(svg):
    """The space between each dynamic and hairpin that stand at one height
    (less than nothing where they overlap), and how long each hairpin is."""
    dynamics, hairpins = _inked(svg)
    gaps = [max(d[0], h[0]) - min(d[2], h[2]) for d in dynamics for h in hairpins
            if d[1] <= h[3] and h[1] <= d[3]]
    return gaps, [h[2] - h[0] for h in hairpins]


def _swell(mark, kind="crescendo", notes=1, value="quarter", place="below", end=None, wedge=""):
    """One bar: `mark` and a hairpin at its first note, stopped after `notes`
    notes of `value`, and `end` (another dynamic) where it stops."""
    tick = {"quarter": 4, "eighth": 2, "16th": 1}[value]
    note = (f'<note><pitch><step>C</step><octave>5</octave></pitch><duration>{tick}</duration>'
            f'<voice>1</voice><type>{value}</type></note>')

    def said(what):
        return f'<direction placement="{place}"><direction-type>{what}</direction-type></direction>'
    stop = said('<wedge type="stop"/>') + (said(f"<dynamics><{end}/></dynamics>") if end else "")
    return _score_text(_one_bar(said(f"<dynamics><{mark}/></dynamics>") + said(f'<wedge type="{kind}"{wedge}/>')
                                + note * notes + stop + note * (16 // tick - notes)))


def _named_alike(svg):
    """A page without the names Verovio makes up afresh for each drawing."""
    svg = re.sub(r"(E[0-9A-F]{3})-[a-z0-9]+", r"\1", svg)
    svg = re.sub(r"#[a-z0-9]+ ", "", svg)
    svg = re.sub(r'(Milestone(?:End)?) [a-z0-9]+"', r'\1"', svg)
    return re.sub(r'(id|href)="#?[^"]*"', "", svg)


def _as_verovio_draws(monkeypatch):
    """Pages as Verovio draws them, nothing moved."""
    monkeypatch.setattr(render, "hairpins_after_dynamics", lambda svg: svg)


def test_a_hairpin_too_short_for_verovio_to_start_after_its_dynamic_is_started_after_it(monkeypatch):
    """The owner: "sometimes the start dynamic of a crescendo overlaps with
    the crescendo".  Verovio 6.4.1 starts a hairpin a quarter of a space
    after the dynamic on its note -- unless that leaves it under a space,
    and then draws it from the note, through the dynamic.  An "mf" with a
    crescendo over one quarter: 2.8 spaces of the dynamic under it; over one
    sixteenth, a "p" 1.3.  Measured on made-up bars: 71 of 147 overlapped."""
    pytest.importorskip("verovio")
    cases = [(mark, kind, value, place) for mark in ("p", "mf", "sfz", "ppp")
             for kind in ("crescendo", "diminuendo") for value in ("quarter", "16th")
             for place in ("below",)] + [("mf", "crescendo", "quarter", "above"),
                                         ("ff", "diminuendo", "eighth", "above")]
    before = []
    for mark, kind, value, place in cases:
        music = _swell(mark, kind, value=value, place=place)
        gaps, lengths = _gaps("".join(render.draw_pages(music)))
        assert len(gaps) == 1 and gaps[0] >= _SPACE / 4 - 1, (mark, kind, value, place, gaps)
        assert lengths[0] >= _SPACE - 1, (mark, kind, value, place, lengths)
        with monkeypatch.context() as patched:
            _as_verovio_draws(patched)
            before.append(_gaps("".join(render.draw_pages(music)))[0][0])
    assert sum(gap < 0 for gap in before) >= len(cases) - 4      # what Verovio drew overlapped
    assert min(before) < -2 * _SPACE


def test_a_hairpin_with_room_after_its_dynamic_is_drawn_as_verovio_draws_it(monkeypatch):
    """Nothing is moved where Verovio had room."""
    pytest.importorskip("verovio")
    music = _swell("mf", notes=3)
    page = "".join(render.draw_pages(music))
    with monkeypatch.context() as patched:
        _as_verovio_draws(patched)
        alone = "".join(render.draw_pages(music))
    hairpin = re.compile(r'<g [^>]*class="hairpin">.*?</g>', re.S)
    assert [_named_alike(h) for h in hairpin.findall(page)] == [_named_alike(h) for h in hairpin.findall(alone)]
    gaps, _lengths = _gaps(page)
    assert gaps[0] == pytest.approx(_SPACE / 4, abs=1)


def test_a_page_with_no_hairpin_to_move_is_handed_back_as_it_came():
    """The device draws a page again after every written note, so a page
    with nothing to move costs a look for two words and no more: the same
    string comes back, not a copy."""
    pytest.importorskip("verovio")
    page = render.draw_pages(_swell("mf", notes=3, end="ff"))[0]
    plain = page.replace('class="hairpin"', 'class="hairpin-x"')
    assert render.hairpins_after_dynamics(plain) is plain
    assert render.hairpins_after_dynamics(page) == page          # room after the mf: nothing moved


def test_a_dynamic_is_measured_by_its_glyphs_as_the_font_has_them():
    """The glyph sizes written into render.py are Leipzig's own, so a
    Verovio with another Leipzig is caught here, not on the page."""
    verovio = pytest.importorskip("verovio")
    import os
    path = os.path.join(os.path.dirname(verovio.__file__), "data", "Leipzig.xml")
    font = {g.get("c"): tuple(int(float(g.get(k))) for k in ("x", "y", "w", "h"))
            for g in ET.parse(path).iter("g") if "E520" <= (g.get("c") or "") <= "E53D"}
    assert font == render._DYNAMIC_GLYPHS


def test_a_hairpin_between_two_dynamics_with_no_room_moves_the_first_dynamic_left():
    """An "mf", a crescendo over one quarter and an "ff" on the next: the
    two dynamics are 0.4 spaces apart.  The hairpin is a space long between
    them and the "mf" stands a space further left, still over its note."""
    pytest.importorskip("verovio")
    page = "".join(render.draw_pages(_swell("mf", end="ff")))
    (first, second), (hairpin,) = _inked(page)
    assert hairpin[2] - hairpin[0] >= _SPACE - 1
    assert hairpin[0] - first[2] >= _SPACE / 4 - 1 and second[0] - hairpin[2] >= _SPACE / 4 - 1
    moved = float(re.search(r'class="dynam" transform="translate\((-?[\d.]+) 0\)', page).group(1))
    assert -(first[2] - first[0]) / 2 <= moved < 0


def test_a_niente_circle_goes_with_its_hairpin():
    pytest.importorskip("verovio")
    for kind in ("crescendo", "diminuendo"):
        page = "".join(render.draw_pages(_swell("mf", kind, wedge=' niente="yes"')))
        gaps, lengths = _gaps(page)
        assert gaps[0] >= _SPACE / 4 - 1 and lengths[0] >= _SPACE - 1
        drawn = re.search(r'class="hairpin">(.*?)</g>', page, re.S).group(1)
        ring = float(re.search(r'<ellipse cx="(-?[\d.]+)"', drawn).group(1))
        ends = [float(x) for x in re.findall(r"(-?[\d.]+),", drawn)]
        # the circle at the point, touching the lines
        assert min(abs(ring - x) for x in ends) == pytest.approx(_SPACE / 4, abs=1)


def test_a_dynamic_in_words_is_measured_by_its_words():
    pytest.importorskip("verovio")
    music = _swell("mf").replace("<mf/>", "<other-dynamics>sub. p</other-dynamics>")
    page = "".join(render.draw_pages(music))
    hairpin = [float(x) for x in re.findall(r"(-?[\d.]+),", re.search(r'class="hairpin">\s*<polyline[^>]*points="([^"]+)"', page).group(1))]
    words = re.search(r'class="dynam">\s*<text x="(-?[\d.]+)"', page)
    # "sub. p" is wider than a space and a half; the hairpin starts past it
    assert min(hairpin) > float(words.group(1)) + 1.5 * _SPACE


def test_two_dynamics_verovio_set_on_one_another_are_left_alone(monkeypatch):
    """An "mf" and an "ff" a sixteenth apart overlap as Verovio spaces them;
    there is no room to make between them by moving the hairpin, so nothing
    is moved."""
    pytest.importorskip("verovio")
    music = _swell("mf", value="16th", end="ff")
    page = render.draw_pages(music)
    assert min(_gaps("".join(page))[0]) < 0               # still overlapping: the limit of this
    with monkeypatch.context() as patched:
        _as_verovio_draws(patched)
        assert [_named_alike(p) for p in render.draw_pages(music)] == [_named_alike(p) for p in page]


def _circled_bar():
    """A percussion bar: a black head and circled crosses, stems up and down,
    one in a chord beside a black head and one on a ledger line."""
    def note(step, octave, head, stem, chord=False):
        return (f"<note>{'<chord/>' if chord else ''}<unpitched><display-step>{step}</display-step>"
                f"<display-octave>{octave}</display-octave></unpitched><duration>1</duration>"
                f"<voice>1</voice><type>quarter</type><stem>{stem}</stem>"
                + (f"<notehead>{head}</notehead>" if head else "") + "</note>")
    notes = (note("F", 5, None, "up") + note("F", 5, "circle-x", "up") + note("C", 5, "circle-x", "down")
             + note("F", 4, None, "up") + note("G", 5, "circle-x", "up", chord=True)
             + note("A", 5, "circle-x", "up"))
    return ("<score-partwise><part-list><score-part id='P1'><part-name/></score-part></part-list>"
            "<part id='P1'><measure number='1'><attributes><divisions>1</divisions><time><beats>4</beats>"
            "<beat-type>4</beat-type></time><clef><sign>percussion</sign></clef></attributes>"
            f"{notes}</measure></part></score-partwise>")


def _heads_and_stems(svg):
    """Each head drawn: (glyph, left, right, y, the stem's left and right or None)."""
    root = ET.fromstring(svg)
    found = []
    in_chords = {id(g) for c in root.iter(f"{_SVG_NS}g") if c.get("class") == "chord" for g in c}
    for group in root.iter(f"{_SVG_NS}g"):
        if group.get("class") not in ("note", "chord") or id(group) in in_chords:
            continue
        stem = next((g for g in group if g.get("class") == "stem"), None)
        edges = None
        if stem is not None:
            path = stem.find(f"{_SVG_NS}path")
            x = float(re.match(r"M(-?[\d.]+)", path.get("d")).group(1))
            edges = (x - float(path.get("stroke-width")) / 2, x + float(path.get("stroke-width")) / 2)
        notes = [group] if group.get("class") == "note" else [g for g in group if g.get("class") == "note"]
        for note in notes:
            for use in note.iter(f"{_SVG_NS}use"):
                glyph = (use.get("{http://www.w3.org/1999/xlink}href") or use.get("href"))[1:5]
                if glyph not in render._HEAD_WIDTH:
                    continue
                x, y, scale = (float(v) for v in render._PLACED.search(use.get("transform")).groups())
                found.append((glyph, x, x + render._HEAD_WIDTH[glyph] * scale, y, edges))
    return found


def test_a_circled_cross_is_drawn_as_wide_as_a_black_head_and_still_meets_its_stem(monkeypatch):
    """The owner, of a suspended-cymbal part: "Circle cross note heads look a
    bit small.  Aren't they supposed to be the size of normal note heads,
    just with a cross inside?"  Leipzig's noteheadCircleX (E0B3) is 249
    units wide, a staff space; its black head (E0A4) 314, 1.26 spaces.
    Drawn at a space of 180 the circle was 179 wide beside a head of 226.
    Now it is 226, its right edge on an up-stem's right edge and its left
    edge on a down-stem's left edge, as a black head's are."""
    pytest.importorskip("verovio")
    page = render.draw_pages(_circled_bar())[0]
    heads = _heads_and_stems(page)
    black = [right - left for glyph, left, right, _, _ in heads if glyph == "E0A4"]
    circled = [h for h in heads if h[0] == "E0B3"]
    assert len(circled) == 4 and black
    for _, left, right, y, stem in circled:
        assert abs((right - left) - black[0]) < 0.5, (left, right, black)
        assert stem is not None
        assert abs(right - stem[1]) < 0.5 or abs(left - stem[0]) < 0.5, (left, right, stem)
    with monkeypatch.context() as patched:
        patched.setattr(render, "circled_heads_full_size", lambda svg: svg)
        before = [h for h in _heads_and_stems(render.draw_pages(_circled_bar())[0]) if h[0] == "E0B3"]
    assert all(round(right - left) == 179 for _, left, right, _, _ in before)
    assert [round(y) for *_, y, _ in before] == [round(y) for *_, y, _ in circled]   # nothing moved up or down


def test_a_ledger_line_reaches_past_a_grown_circled_cross_as_far_as_before():
    """An up-stem circle on a ledger line grows to the left; the ledger line
    had reached 0.26 of a space past the small head on both sides, and still
    does past the larger one, instead of stopping at its edge."""
    pytest.importorskip("verovio")
    page = render.draw_pages(_circled_bar())[0]
    ledger = re.search(r'class="ledgerLines[^"]*">\s*<path d="M(-?[\d.]+) (-?[\d.]+) L(-?[\d.]+) ', page)
    left, y, right = float(ledger.group(1)), float(ledger.group(2)), float(ledger.group(3))
    (_, head_left, head_right, _, _), = [h for h in _heads_and_stems(page) if h[0] == "E0B3" and h[3] == y]
    assert abs((head_left - left) - (right - head_right)) < 1
    assert head_left - left > 0.2 * _SPACE


def test_a_page_with_no_circled_cross_is_handed_back_as_it_came():
    pytest.importorskip("verovio")
    page = render.draw_pages(_circled_bar().replace("circle-x", "x"))[0]
    assert render.circled_heads_full_size(page) is page


def test_the_head_widths_written_into_render_are_leipzigs_own():
    """A Verovio with another Leipzig is caught here, not on the page."""
    verovio = pytest.importorskip("verovio")
    import os
    path = os.path.join(os.path.dirname(verovio.__file__), "data", "Leipzig.xml")
    font = {g.get("c"): float(g.get("w")) for g in ET.parse(path).iter("g") if g.get("c") in render._HEAD_WIDTH}
    assert font == render._HEAD_WIDTH
    widths = {g.get("c"): float(g.get("w")) for g in ET.parse(path).iter("g") if g.get("c") in render._HEAD_WIDTHS}
    assert widths == render._HEAD_WIDTHS


# ------------------------------------------------------ let ring, to the bar's end

def _ringing(notes, divisions=840):
    """One percussion bar of 4/4 at `divisions`; `notes` as (value in
    quarters, what: "ring", "tie-start", "tie-stop", "plain" or "rest", head)."""
    body = ""
    for quarters, what, head in notes:
        length = round(quarters * divisions)
        value = {4: "whole", 2: "half", 1: "quarter"}[quarters]
        if what == "rest":
            body += f"<note><rest/><duration>{length}</duration><voice>1</voice><type>{value}</type></note>"
            continue
        tie = {"tie-start": '<tie type="start"/>', "tie-stop": '<tie type="stop"/>'}.get(what, "")
        tied = {"ring": '<tied type="let-ring"/>', "tie-start": '<tied type="start"/>',
                "tie-stop": '<tied type="stop"/>'}.get(what)
        body += (f"<note><unpitched><display-step>{'G' if head else 'C'}</display-step>"
                 f"<display-octave>5</display-octave></unpitched><duration>{length}</duration>{tie}"
                 f"<voice>1</voice><type>{value}</type>" + (f"<notehead>{head}</notehead>" if head else "")
                 + (f"<notations>{tied}</notations>" if tied else "") + "</note>")
    return _score_text(f'<measure number="1"><attributes><divisions>{divisions}</divisions><time><beats>4</beats>'
                       f'<beat-type>4</beat-type></time><clef><sign>percussion</sign></clef></attributes>'
                       f'{body}</measure>')


def _arcs(svg, kind="lv"):
    """Each arc of the kind drawn: (left, right, its line's height)."""
    found = []
    for path in re.findall(rf'class="{kind}">\s*<path d="([^"]+)"', svg):
        numbers = [float(v) for v in re.findall(r"-?[\d.]+", path)]
        found.append((min(numbers[0], numbers[6]), max(numbers[0], numbers[6]), numbers[1]))
    return found


def _heads(svg):
    return [(float(x), float(y)) for x, y in re.findall(
        r'class="notehead">\s*<use [^>]*translate\((-?[\d.]+),\s*(-?[\d.]+)\)', svg)]


def _barline(svg):
    return float(re.search(r'class="barLine">\s*<path d="M(-?[\d.]+)', svg).group(1))


def test_a_let_ring_arc_runs_from_its_head_to_the_end_of_its_bar(monkeypatch):
    """The owner, of a circled cross let ring in a percussion part: the
    original prints the arc going right from the head, the reading drew "a
    tiny cap just above the notehead".  Verovio 6.4.1 ends a let-ring 1.25
    of the file's divisions after the note begins; at 840 to a quarter (that
    part's) the arc was 86 units wide over a head 227 wide, drawn backwards.
    Now it starts right of the head and stops half a space before the
    barline, over a rest as well (the note rings through it)."""
    pytest.importorskip("verovio")
    for notes in ([(4, "ring", "circle-x")], [(1, "ring", None), (1, "rest", None), (2, "rest", None)]):
        page = render.draw_pages(_ringing(notes))[0]
        (left, right, _y), = _arcs(page)
        (head_x, _), = _heads(page)
        assert left > head_x + _SPACE                     # right of the head, not over it
        assert _barline(page) - right == pytest.approx(_SPACE / 2, abs=2)
        with monkeypatch.context() as patched:
            patched.setattr(render, "let_ring_to_bar_end", lambda svg: svg)
            (was_left, was_right, _), = _arcs(render.draw_pages(_ringing(notes))[0])
        assert was_right - was_left < _SPACE              # what the owner saw


def test_a_let_ring_stops_short_of_the_next_note_of_its_voice():
    """An arc that reaches the next head reads as a tie to it: with a note
    after it in the bar, the arc stops a space before that note and is two
    and a half spaces long at most."""
    pytest.importorskip("verovio")
    page = render.draw_pages(_ringing([(1, "ring", None), (1, "rest", None), (1, "plain", None),
                                       (1, "rest", None)]))[0]
    (left, right, _), = _arcs(page)
    first, second = sorted(x for x, _ in _heads(page))
    assert left > first and second - right >= _SPACE - 1
    assert _SPACE <= right - left <= 2.5 * _SPACE + 1


def test_a_tie_to_a_following_note_is_drawn_as_verovio_draws_it(monkeypatch):
    """Only the let-ring arcs are drawn again: a tie between two notes, in
    the same bar as a let ring, comes out exactly as Verovio drew it."""
    pytest.importorskip("verovio")
    music = _ringing([(1, "ring", None), (1, "rest", None), (1, "tie-start", None), (1, "tie-stop", None)])
    page = render.draw_pages(music)[0]
    with monkeypatch.context() as patched:
        patched.setattr(render, "let_ring_to_bar_end", lambda svg: svg)
        alone = render.draw_pages(music)[0]
    tie = re.compile(r'<g [^>]*class="tie">.*?</g>', re.S)
    assert len(tie.findall(page)) == 1
    assert [_named_alike(t) for t in tie.findall(page)] == [_named_alike(t) for t in tie.findall(alone)]
    assert _arcs(page) != _arcs(alone)


def test_a_page_with_no_let_ring_is_handed_back_as_it_came():
    pytest.importorskip("verovio")
    page = render.draw_pages(_ringing([(2, "tie-start", None), (2, "tie-stop", None)]))[0]
    assert render.let_ring_to_bar_end(page) is page


# ------------------------------------------- a page drawn with less writing out


def _one_line_page():
    music, bars = render.five_for_one(CHANGES)
    made = render.toolkit()
    assert made.loadData(music)
    return made.renderToSVG(1), bars


def test_a_page_with_a_staff_on_one_line_is_written_as_the_tree_would_write_it_without_the_tree():
    """Reading the page into a tree and writing it out again was 25 ms of
    every page the editor drew of a part with a staff on one line, in
    Pyodide (2026-12-11); the text is changed in place and comes out the
    same to the byte."""
    raw, bars = _one_line_page()
    quick = render._off_the_page_as_text(raw, bars)
    assert quick is not None
    assert quick == render._off_the_page_as_tree(raw, bars)
    assert render.off_the_page(raw, bars) == quick
    # and again on a page another pass has written out already
    assert render._off_the_page_as_text(quick, bars) == render._off_the_page_as_tree(quick, bars)


def test_a_page_the_quick_way_cannot_be_sure_of_is_written_by_the_tree():
    raw, bars = _one_line_page()
    for odd in (raw.replace("<desc>", "<desc>&#160;", 1),            # ElementTree writes the character
                raw.replace("</defs>", '<g class="x"></g></defs>', 1),  # ... and the element shut in one
                raw.replace("</defs>", "</defs><!-- a note -->", 1),     # ... and no comment
                raw.replace("<desc>", "<desc>a > b", 1)):                # ... and the > as &gt;
        assert render._off_the_page_as_text(odd, bars) is None
        assert render.off_the_page(odd, bars) == render._off_the_page_as_tree(odd, bars)


def test_the_passes_made_on_one_tree_hand_verovio_what_they_made_one_after_another():
    """The file was read three times and written out two or three for every
    page the editor drew (2026-12-11); now once each, with the same result."""
    rolled = CHANGES.replace(
        "<type>whole</type></note>",
        "<type>whole</type><cue/><notations><ornaments><tremolo>3</tremolo></ornaments></notations></note>", 1)
    odd = CHANGES.replace("<type>whole</type></note>",
                          "<type>whole</type><notehead>triangle</notehead></note>", 1)
    timed = _marked("<words>Allegro</words>", METRONOME)
    for music in (CHANGES, rolled, odd, timed, _again(), _percussion((None, "F4"), (5, "F4")), "<score-partwise/>"):
        assert render._prepared(music, frozenset()) == render._prepared_apart(music, frozenset())
    assert render._prepared(timed, frozenset())[0] == render.for_verovio(timed)


def _again_with_everything():
    """A sign for four bars in a file every other pass has something to do in too."""
    music = _again(inside=("", "", "", ""))
    music = music.replace("<type>whole</type></note>", "<type>whole</type><notehead>square</notehead></note>", 1)
    music = music.replace("</clef></attributes>", "</clef><staff-details><staff-lines>5</staff-lines></staff-details>"
                          "</attributes><direction><direction-type><words>Allegro</words></direction-type>"
                          "<direction-type><metronome><beat-unit>quarter</beat-unit><per-minute>90</per-minute>"
                          "</metronome></direction-type></direction>", 1)
    return music.replace("<measure number='9'>", "<measure number='9'><attributes><staff-details>"
                         "<staff-lines>1</staff-lines></staff-details></attributes>", 1)


def test_a_page_with_a_sign_for_several_bars_is_made_on_one_tree_as_it_was_in_passes():
    """The passes began again one after another wherever such a sign was
    found, which is where the reading and writing was dearest: 584 ms of
    `_prepared` against 113 on a page without one (stress part, node's
    Pyodide on a busy PC, 2026-12-22)."""
    for music in (_again(), _again(2, ("", "", "", "")), _again(inside=("", "", "", "E")), _again_with_everything()):
        made = render._prepared(music, frozenset())
        assert made == render._prepared_apart(music, frozenset())
    assert made[1] and made[2] and made[4]


@pytest.mark.parametrize("music, options", [
    (_again(), {}), (_again(2, ("", "", "", "")), {}), (_again(breaks=(7,)), {"breaks": "line"}),
    (_again(breaks=(4, 9)), {"breaks": "line"}), (_again_with_everything(), {})])
def test_a_sign_for_several_bars_is_put_on_the_page_as_the_tree_would_put_it_without_the_tree(
        music, options, monkeypatch):
    file, signs, *_ = render._prepared(music, frozenset())
    made = render.toolkit()
    made.setOptions(options)
    assert signs and made.loadData(file)
    pages = [made.renderToSVG(n + 1) for n in range(made.getPageCount())]
    assert render._repeat_signs_as_text(pages[0], signs) is not None
    quick = render.with_repeat_signs(pages, signs)
    monkeypatch.setattr(render, "_repeat_signs_as_text", lambda *_: None)
    assert quick == render.with_repeat_signs(pages, signs)
    assert bool(quick[1]) == (options != {} and 'number=\'7\'><print' in music)


def test_the_page_after_the_ones_drawn_is_found_from_the_end_as_it_was_from_the_start():
    pages = {"m-0-0": 1, "m-0-1": 1, "m-0-2": 0, "m-0-3": 1, "m-0-4": 2, "m-0-5": 2, "m-0-6": 3,
             "m-1-0": 0, "m-1-4": 0}

    class Made:
        asked = 0

        def getPageWithElement(self, name):
            Made.asked += 1
            return pages[name]

    music = "".join(f'<measure id="{name}">' for name in pages)
    assert render._following(Made(), music, 1) == "m-0-4"
    assert Made.asked < len(pages)
    assert render._following(Made(), music, 2) == "m-0-6"
    assert render._following(Made(), music, 3) is None


def test_a_sign_repeating_bars_that_are_themselves_under_a_sign_is_drawn_as_a_sign():
    """The owner, 2026-12-13: a second four-bar sign put in straight after the
    first (bars 292-295 repeating 288-291) was said in words, because the
    first sign's bars had already been emptied when the second was held
    against them."""
    note = "<note><pitch><step>{}</step><octave>5</octave></pitch><duration>4</duration><type>whole</type></note>"
    empty = "<forward><duration>4</duration></forward>"
    sign = "<attributes><measure-style><measure-repeat type='{}'>{}</measure-repeat></measure-style></attributes>"
    bars = [note.format(s) for s in "FGAC"] + ([empty] * 3 + [note.format("C")]) * 2 + [note.format("D")]
    bars[0] = ("<attributes><divisions>1</divisions><time><beats>4</beats><beat-type>4</beat-type></time>"
               "<clef><sign>G</sign><line>2</line></clef></attributes>") + bars[0]
    bars[4] = sign.format("start", "4") + bars[4]
    bars[8] = sign.format("stop", "") + sign.format("start", "4") + bars[8]
    bars[12] = sign.format("stop", "") + bars[12]
    music = ("<score-partwise><part-list><score-part id='P1'><part-name/></score-part></part-list><part id='P1'>"
             + "".join(f"<measure number='{n}'>{b}</measure>" for n, b in enumerate(bars, 1)) + "</part></score-partwise>")
    svg = render.draw_pages(music)[0]
    assert svg.count('class="multiRpt"') == 2 and "Repeat the last" not in svg.replace("\u00a0", " ")



def test_a_sign_written_out_over_bars_whose_bars_before_are_held_under_a_sign_is_drawn_as_a_sign():
    """The owner, 2026-12-13: a four-bar sign written out by the editor (bars
    304-307) after a sign whose bars the reading holds empty was said in
    words: its notes were held against the empty bars, not what they play."""
    note = "<note><pitch><step>{}</step><octave>5</octave></pitch><duration>4</duration><type>whole</type></note>"
    empty = "<forward><duration>4</duration></forward>"
    sign = "<attributes><measure-style><measure-repeat type='{}'>{}</measure-repeat></measure-style></attributes>"
    bars = [note.format(s) for s in "FGAC"] + [empty] * 4 + [note.format(s) for s in "FGAC"] + [note.format("D")]
    bars[0] = ("<attributes><divisions>1</divisions><time><beats>4</beats><beat-type>4</beat-type></time>"
               "<clef><sign>G</sign><line>2</line></clef></attributes>") + bars[0]
    bars[4] = sign.format("start", "4") + bars[4]
    bars[8] = sign.format("stop", "") + sign.format("start", "4") + bars[8]
    bars[12] = sign.format("stop", "") + bars[12]
    music = ("<score-partwise><part-list><score-part id='P1'><part-name/></score-part></part-list><part id='P1'>"
             + "".join(f"<measure number='{n}'>{b}</measure>" for n, b in enumerate(bars, 1)) + "</part></score-partwise>")
    svg = render.draw_pages(music)[0]
    assert svg.count('class="multiRpt"') == 2 and "Repeat the last" not in svg.replace("\u00a0", " ")

@pytest.mark.parametrize("count", [3, 5])
def test_a_sign_over_any_number_of_bars_has_as_many_slashes_between_its_dots(count):
    """The owner, 2026-12-13: "just make it create the sign with 2, 3, 4, 5
    diagonal lines between the dots"; three and five were said in words."""
    note = "<note><pitch><step>{}</step><octave>5</octave></pitch><duration>4</duration><type>whole</type></note>"
    bars = [note.format("FGACE"[k]) for k in range(count)] + ["<forward><duration>4</duration></forward>"] * count
    bars.append(note.format("D"))
    bars[0] = ("<attributes><divisions>1</divisions><time><beats>4</beats><beat-type>4</beat-type></time>"
               "<clef><sign>G</sign><line>2</line></clef></attributes>") + bars[0]
    bars[count] = f"<attributes><measure-style><measure-repeat type='start'>{count}</measure-repeat></measure-style></attributes>" + bars[count]
    bars[2 * count] = "<attributes><measure-style><measure-repeat type='stop'/></measure-style></attributes>" + bars[2 * count]
    music = ("<score-partwise><part-list><score-part id='P1'><part-name/></score-part></part-list><part id='P1'>"
             + "".join(f"<measure number='{n}'>{b}</measure>" for n, b in enumerate(bars, 1)) + "</part></score-partwise>")
    svg = render.draw_pages(music)[0]
    assert svg.count('class="multiRpt"') == 1 and "Repeat the last" not in svg.replace("\u00a0", " ")
    sign = re.search(r'class="multiRpt"><path d="([^"]+)"', svg).group(1)
    assert sign.count("l-362 -484") == count            # one slash a bar
