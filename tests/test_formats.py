"""Notation files in and out (`sheeets.formats`): the registry, and the
formats that need nothing but what the server already has.

What each format keeps of a real drum-kit part was measured by hand and is in
`docs/formats.md`; these tests hold down the wiring and the lossless pair.
"""

import io
import zipfile
from xml.etree import ElementTree as ET

import pytest

from sheeets import edits, formats
from sheeets.formats import builtin, converters
from tests.test_edits import FOUR, note, score

KIT = ET.tostring(edits.finish(score(
    note("x:G5", "eighth", 2, head="x") * 8,
    note("x:C5", "half", 8, extra="<notations><ornaments><tremolo type=\"single\">3</tremolo>"
                                  "</ornaments></notations>") * 2,
    clef="percussion")).getroot(), encoding="UTF-8", xml_declaration=True)


def test_a_format_is_added_by_registering_it_and_the_listing_asks_no_format_by_name():
    class Braille:
        name, label, extension, media_type = "braille", "Braille", ".brf", "text/plain"
        lossy, note = True, "Dots."

        def available(self):
            return False

        def write(self, musicxml):
            return b""

    formats.register_exporter(Braille())
    try:
        assert formats.exporter("braille").label == "Braille"
        listed = {f["name"]: f for f in formats.listing()["export"]}
        assert listed["braille"] == {"name": "braille", "label": "Braille", "extension": ".brf",
                                     "media_type": "text/plain", "lossy": True, "note": "Dots.",
                                     "available": False}
    finally:
        formats._EXPORTERS.pop("braille")


def test_every_registered_format_follows_its_protocol_and_says_what_it_loses():
    assert all(isinstance(i, formats.Importer) for i in formats.importers())
    assert all(isinstance(e, formats.Exporter) for e in formats.exporters())
    for one in formats.importers() + formats.exporters():
        assert one.note and (one.lossy or one.name in ("musicxml", "mxl")), one.name


def test_musicxml_goes_out_and_comes_back_byte_for_byte_plain_and_compressed():
    for name in ("musicxml", "mxl"):
        written = formats.exporter(name).write(KIT)
        reader = formats.importer_for(f"kit{formats.exporter(name).extension}", written)
        assert reader.name == name and reader.read(written) == KIT


def test_a_file_is_known_by_what_is_in_it_before_what_it_is_called():
    packed = formats.exporter("mxl").write(KIT)
    assert formats.importer_for("kit.musicxml", packed).name == "mxl"
    assert formats.importer_for("kit.mxl", KIT).name == "musicxml"
    assert formats.importer_for("kit.mid", b"MThd\x00\x00\x00\x06").name == "midi"
    assert formats.importer_for("tune.txt", b"X:1\nT:Tune\nK:D\nD2E2|\n").name == "abc"
    assert formats.importer_for("a.krn", b"**kern\n4c\n*-\n").name == "humdrum"
    assert formats.importer_for("scan.pdf", b"%PDF-1.7") is None
    assert formats.importer_for("notes.xml", b"<html/>") is None


def test_a_musescore_file_is_not_taken_for_compressed_musicxml():
    """Both are zips with a container that names a root file; MuseScore's
    root is a .mscx."""
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        archive.writestr("META-INF/container.xml", '<container><rootfiles><rootfile '
                         'full-path="score.mscx"/></rootfiles></container>')
        archive.writestr("score.mscx", '<museScore version="4.20"/>')
    assert formats.importer_for("score.zip", out.getvalue()).name == "musescore"


def test_musicxml_that_cannot_be_a_version_is_refused_with_the_reason():
    reader = formats.importer_for("x.musicxml", KIT)
    for data, why in ((b"<score-partwise><part>", "well-formed"),
                      (b"<score-timewise/>", "score-partwise"),
                      (b"<score-partwise><part-list/></score-partwise>", "no bars")):
        with pytest.raises(formats.Unreadable, match=why):
            reader.read(data)


def test_a_compressed_file_without_music_or_damaged_is_refused():
    empty = io.BytesIO()
    with zipfile.ZipFile(empty, "w") as archive:
        archive.writestr("readme.txt", "nothing")
    mxl = builtin.CompressedMusicXML()
    assert not mxl.sniff(empty.getvalue()) and not mxl.sniff(b"PK\x03\x04 not a zip")
    with pytest.raises(formats.Unreadable, match="no MusicXML"):
        mxl.read(empty.getvalue())
    with pytest.raises(formats.Unreadable, match="damaged"):
        mxl.read(b"PK\x03\x04 not a zip")


def test_mei_keeps_the_crosses_and_the_roll_of_a_percussion_bar():
    mei = formats.exporter("mei").write(KIT).decode()
    assert mei.count("<note ") == 10 and mei.count('head.shape="x"') == 8
    assert "<bTrem" in mei or "stem.mod" in mei or "trem" in mei.lower()


def test_midi_and_pdf_and_page_pictures_are_written():
    assert formats.exporter("midi").write(KIT)[:4] == b"MThd"
    assert formats.exporter("pdf").write(KIT)[:4] == b"%PDF"
    for name, magic in (("svg", b"<svg"), ("png", b"\x89PNG")):
        with zipfile.ZipFile(io.BytesIO(formats.exporter(name).write(KIT))) as archive:
            assert archive.read(archive.namelist()[0])[:4] == magic


def test_the_page_pictures_draw_a_multi_bar_rest_as_the_viewer_does():
    """A bar with its number, as `server/render.options` has it: Verovio's own
    choice drew a rest of two to four bars as the old rest signs."""
    rest = note("bar", "whole", 16)
    three = "<attributes><measure-style><multiple-rest>3</multiple-rest></measure-style></attributes>"
    tree = edits.finish(score(FOUR, three + rest, rest, rest, FOUR))
    xml = ET.tostring(tree.getroot())
    with zipfile.ZipFile(io.BytesIO(formats.exporter("svg").write(xml))) as archive:
        page = archive.read(archive.namelist()[0]).decode()
    assert 'class="multiRest"' in page and 'href="#E4E2' not in page


def test_the_pdf_page_is_a_sheet_of_paper_with_the_music_at_its_own_size():
    """MuPDF does not apply the viewBox of the drawing nested in Verovio's
    page: the first PDF was two noteheads filling the sheet.  The music has
    to sit on an A4 page at a size that leaves it inside the sheet."""
    import fitz

    doc = fitz.open("pdf", formats.exporter("pdf").write(KIT))
    page = doc[0]
    assert (round(page.rect.width), round(page.rect.height)) == (595, 842)
    drawn = [d["rect"] for d in page.get_drawings()]
    left, right = min(r.x0 for r in drawn), max(r.x1 for r in drawn)
    assert 0 <= left < 100 and 150 < right <= 595
    assert max(r.y1 for r in drawn) < 842 / 2          # two bars: the top of the page only


def test_a_converter_that_is_not_installed_is_listed_as_missing_not_hidden(monkeypatch):
    monkeypatch.setattr(converters.importlib.util, "find_spec", lambda name: None)
    monkeypatch.setattr(converters, "_musescore", lambda: None)
    listed = {f["name"]: f for f in formats.listing()["import"]}
    assert {"musicxml", "mxl", "musescore", "mei", "midi", "abc", "humdrum"} <= set(listed)
    assert listed["musicxml"]["available"] and not listed["midi"]["available"]
    assert not listed["musescore"]["available"]
    with pytest.raises(formats.Unreadable, match="not installed"):
        converters.MuseScore().read(b"<museScore/>")


def test_plain_notes_survive_every_lossless_format_as_the_same_notes():
    plain = ET.tostring(edits.finish(score(FOUR, FOUR)).getroot())
    for name in ("musicxml", "mxl"):
        back = formats.importer_for("x", formats.exporter(name).write(plain)).read(
            formats.exporter(name).write(plain))
        assert back == plain


def test_a_lilypond_header_is_written_from_what_the_file_states_not_guessed():
    """musicxml2ly guesses a header from where the credits stand: measured on
    a file with every field, the part's name came out as the poet and the
    lyricist was lost.  The header is written from the file's own fields."""
    from xml.etree import ElementTree as ET

    from sheeets import front_matter
    from sheeets.formats.builtin import _lilypond_header

    root = ET.fromstring('<score-partwise><part-list><score-part id="P1"><part-name/>'
                         '</score-part></part-list><part id="P1"><measure number="1"/></part>'
                         '</score-partwise>')
    tree = ET.ElementTree(root)
    front_matter.set_field(tree, "title", 'The "Lantern" March')
    front_matter.set_field(tree, "lyricist", "Words by A. Poet")
    front_matter.set_field(tree, "part", "Side Drum")
    converted = b'\version "2.24.4"\n\header {\n    poet = "Side Drum"\n    }\n\score { }\n'
    text = _lilypond_header(converted, ET.tostring(root)).decode()
    assert 'title = "The \\"Lantern\\" March"' in text
    assert 'poet = "Words by A. Poet"' in text and 'instrument = "Side Drum"' in text
    assert text.count("\header") == 1 and "\score { }" in text


def test_a_file_that_states_nothing_keeps_the_converters_header():
    from sheeets.formats.builtin import _lilypond_header

    converted = b'\version "2.24.4"\n\header {\n    title = "x"\n    }\n'
    plain = b'<score-partwise><part-list/></score-partwise>'
    assert _lilypond_header(converted, plain) == converted


def _content(doc) -> bytes:
    """Every drawing stream of a PDF, the page's and its forms'."""
    return b"".join(doc.xref_stream(x) or b"" for x in range(1, doc.xref_length())
                    if doc.xref_get_key(x, "Subtype")[1] == "/Form"
                    or doc.xref_get_key(x, "Type")[1] == "/Page")


def test_a_pdf_strokes_lines_and_fills_signs_without_an_outline():
    """The owner, 2026-12-20: "all the way zoomed out everything looks very
    'Bold', but if I zoom in it looks fine".  Every glyph, beam and letter
    was filled and then stroked with a line a fiftieth of a point wide
    (Verovio's page strokes every path by its stylesheet; the export set
    `stroke` on the whole drawing).  A viewer draws no line thinner than a
    pixel, so zoomed out each sign gained a pixel all round.  Only what
    Verovio gives a width (staff lines, stems, barlines, ties) is a line."""
    import re

    import fitz

    page = _first_svg(KIT)
    lines = len(re.findall(r'stroke-width="', page))
    content = _content(fitz.open("pdf", formats.exporter("pdf").write(KIT)))
    strokes = len(re.findall(rb"(?<![\w.])[Ss](?![\w])", content))
    fills = len(re.findall(rb"(?<![\w.])f\*?(?![\w])", content))
    assert fills > 10 and 0 < strokes <= lines


def _first_svg(music: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(formats.exporter("svg").write(music))) as archive:
        return archive.read(archive.namelist()[0]).decode()


def test_a_sign_over_four_bars_is_exported_as_the_view_draws_it():
    """The owner, 2026-12-20: "the repeat multiple bars system breaks and
    shows 2 blank bars, then a repeat sign for 2 bars instead of the actual
    4 bars repeat".  The export laid the file out with a toolkit of its own,
    where Verovio draws a four-bar `<measure-repeat>` as its two-bar sign
    after empty bars; the view builds the sign itself
    (`render._repeat_sign`).  The pages exported are the view's."""
    from tests.test_server_render import _again, _drawn_notes, _measures

    bars = _measures(_first_svg(_again().encode()))
    assert [_drawn_notes(m) for m in bars] == [1, 1, 1, 1, 0, 0, 0, 0, 1]
    signs = [sum(g.get("class") == "multiRpt" for g in m.iter()) for m in bars]
    assert signs == [0, 0, 0, 0, 0, 1, 0, 0, 0]


def test_a_page_the_view_wrote_again_is_still_a_sheet_of_paper():
    """The view writes some pages out again through ElementTree (the sign
    over four bars), which puts the namespaces before `width`: the first
    export of such a page took it for one with no size and drew it ten
    times too large."""
    import fitz

    from tests.test_server_render import _again

    page = fitz.open("pdf", formats.exporter("pdf").write(_again().encode()))[0]
    drawn = [d["rect"] for d in page.get_drawings()]
    assert 0 <= min(r.x0 for r in drawn) < 100 and max(r.x1 for r in drawn) <= 595
    assert max(r.y1 for r in drawn) < 842 / 2


def test_the_note_of_a_tempo_mark_is_printed():
    """Verovio writes the note of "♩ = 90" as a character of its music font
    (Leipzig, U+ECA5), which MuPDF does not have: every tempo of a real part
    came out "= 90".  It is written as the same note in Unicode, which
    MuPDF's own fonts draw."""
    import fitz

    tempo = ("<direction placement='above'><direction-type><metronome><beat-unit>quarter</beat-unit>"
             "<per-minute>90</per-minute></metronome></direction-type><sound tempo='90'/></direction>")
    music = ET.tostring(edits.finish(score(tempo + FOUR, FOUR)).getroot())
    assert "\uECA5" in _first_svg(music)
    text = fitz.open("pdf", formats.exporter("pdf").write(music))[0].get_text()
    assert "\u2669" in text and "90" in text


def test_a_tempo_is_bold_and_a_dynamic_italic_as_the_view_sets_them():
    """MuPDF reads no stylesheet, and Verovio sets a tempo's words bold and
    words and dynamics italic by its stylesheet: the PDF had them plain."""
    flat = builtin._flat('<svg width="2100px" height="2970px"><svg class="definition-scale" viewBox="0 0 21000 29700">'
                         '<g id="a" class="tempo"><text>x</text></g><g class="dir placed"><text>y</text></g>'
                         '<g class="label"><text>z</text></g><g class="tempoish"/></svg></svg>')
    # on the text itself: MuPDF takes neither from a group round it
    assert '<g id="a" class="tempo"><text font-weight="bold">x</text>' in flat
    assert '<g class="dir placed"><text font-style="italic">y</text>' in flat
    assert '<text font-weight="normal">z</text>' in flat and '<g class="tempoish"/>' in flat
