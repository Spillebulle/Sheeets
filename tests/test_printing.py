"""A piece as Play shows it, as a PDF (`server.printing` and its route): the
player's pages, their paper and their markings where Play draws them."""

import pymupdf
import pytest

from sheeets.server import printing
from tests.test_edits import FOUR
from tests.test_server_editing import plain, read  # noqa: F401
from tests.test_server_actions import finish  # noqa: F401
from tests.test_server_api import client, settings, signed_in, upload, worker  # noqa: F401

# A square of red at the middle of the page's width, a tenth of it wide, as
# the device's drawing code writes one (`marksvg.ts`), in units of 1000 across.
SQUARE = '<path d="M450 450h100v100h-100z" fill="#D93025" transform="matrix(1 0 0 1 0 0)"/>'


def _pixel(doc, page: int, fx: float, fy_of_width: float) -> tuple[int, int, int]:
    sheet = doc[page]
    pix = sheet.get_pixmap(dpi=50)
    x = int(fx * pix.width)
    y = int(fy_of_width * pix.width)
    return pix.pixel(x, y)[:3]


def test_only_what_the_markings_drawing_writes_is_kept():
    """It comes from the device and goes to MuPDF: nothing that could name a
    file, and nothing beyond groups, paths and text."""
    dirty = ('<g transform="translate(1 2)" onload="x"><path d="M0 0h1" fill="red" style="x"/>'
             '<image href="file:///etc/passwd"/><text x="1" y="2" font-size="9">p<tspan>f</tspan></text></g>')
    clean = printing.clean_marks(dirty)
    assert "image" not in clean and "onload" not in clean and "style" not in clean
    assert '<path d="M0 0h1" fill="red"' in clean and ">p<tspan>f</tspan></text>" in clean
    with pytest.raises(printing.Unprintable):
        printing.clean_marks("<g>")


def test_a_page_of_the_reading_is_printed_on_the_paper_with_its_markings_where_play_draws_them():
    from tests.test_server_render import _again
    from sheeets.formats import builtin

    pages = builtin._pages(_again().encode())
    white = pymupdf.open("pdf", printing.score_pdf(pages, "white", {1: SQUARE}))
    assert (round(white[0].rect.width), round(white[0].rect.height)) == (595, 842)
    assert _pixel(white, 0, 0.5, 0.5) == (0xD9, 0x30, 0x25)
    assert _pixel(white, 0, 0.9, 1.3) == (255, 255, 255)
    warm = pymupdf.open("pdf", printing.score_pdf(pages, "warm", {}))
    assert _pixel(warm, 0, 0.9, 1.3) == (0xF4, 0xEC, 0xD8)
    night = pymupdf.open("pdf", printing.score_pdf(pages, "night", {}))
    assert _pixel(night, 0, 0.9, 1.3) == (0x0E, 0x0F, 0x12)
    # the music is white on night paper: the brightest of it, where white has none
    assert max(sum(night[0].get_pixmap(dpi=50).pixel(x, y)[:3]) for x in range(0, 400) for y in range(30, 60)) > 600


def test_an_original_is_printed_as_its_own_pages_with_the_markings_over_it(tmp_path):
    original = pymupdf.open()
    for _ in range(2):
        original.new_page(width=612, height=792).insert_text((72, 72), "Allegro")
    path = tmp_path / "original.pdf"
    original.save(path)
    doc = pymupdf.open("pdf", printing.scan_pdf(path, "application/pdf", None, "white", {2: SQUARE}))
    assert doc.page_count == 2 and (round(doc[0].rect.width), round(doc[0].rect.height)) == (612, 792)
    assert "Allegro" in doc[0].get_text()                     # the original's own page, not a picture
    assert _pixel(doc, 1, 0.5, 0.5) == (0xD9, 0x30, 0x25) and _pixel(doc, 0, 0.5, 0.5) == (255, 255, 255)
    night = pymupdf.open("pdf", printing.scan_pdf(path, "application/pdf", None, "night", {}))
    assert _pixel(night, 0, 0.9, 1.2) == (0x0E, 0x0F, 0x12)


def test_the_print_route_draws_the_pages_play_is_sent_for_the_players_settings(read):
    client, piece, version = read
    asked = client.post(f"/api/pieces/{piece}/print", json={
        "version": version, "print": "s2100x3350?hide=title", "paper": "white", "marks": {"1": SQUARE}})
    assert asked.status_code == 200 and asked.content[:4] == b"%PDF"
    doc = pymupdf.open("pdf", asked.content)
    index = client.get(f"/api/versions/{version}/view/s2100x3350?hide=title").json()
    assert doc.page_count == index["pages"]
    assert round(doc[0].rect.height / doc[0].rect.width, 2) == round(3350 / 2100, 2)
    assert _pixel(doc, 0, 0.5, 0.5) == (0xD9, 0x30, 0x25)
    assert client.post(f"/api/pieces/{piece}/print", json={"version": version, "paper": "pink"}).status_code == 422
    assert client.post(f"/api/pieces/{piece}/print", json={"version": version, "print": "nope"}).status_code == 404
    original = client.post(f"/api/pieces/{piece}/print", json={"surface": "scan"})
    assert original.status_code == 200 and pymupdf.open("pdf", original.content).page_count >= 1


def test_the_highlighter_goes_under_the_music_so_the_notes_stay_black():
    """Play blends the highlighter's canvas with the page (multiply): the
    notes under a stroke stay black.  Laid over the music in the PDF, they
    came out brown; laid under it, they are as in Play."""
    from tests.test_server_render import _again
    from sheeets.formats import builtin

    pages = builtin._pages(_again().encode())
    glow = '<path d="M0 0h1000v400h-1000z" fill="#FFD400" opacity="0.4"/>'
    doc = pymupdf.open("pdf", printing.score_pdf(pages, "white", {}, under={1: glow}))
    pix = doc[0].get_pixmap(dpi=100)
    darkest = min(sum(pix.pixel(x, y)[:3]) for x in range(0, pix.width, 2) for y in range(0, int(pix.width * 0.4), 2))
    assert darkest < 60
    assert pix.pixel(pix.width - 5, 5)[:3] != (255, 255, 255)     # the stroke is there
