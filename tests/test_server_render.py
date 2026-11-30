"""Uploads checked by their contents, scan pages as PNG, readings as SVG."""

import io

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
