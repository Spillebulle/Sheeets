"""Pictures for the review screen, and the check every upload passes first.

A file is judged by its first bytes, never its name.  The reading is drawn by
Verovio with each measure tagged with its printed number (`data-n`), which is
what a doubt names, so the screen can outline the bar a doubt is about.
"""

from __future__ import annotations

import io
from pathlib import Path
from xml.etree import ElementTree as ET

import fitz
from PIL import Image

PDF = "application/pdf"
# Part of the cache key for drawn pages: change it when the drawing changes,
# or every reading already drawn keeps the old pictures.
LAYOUT = "5"


class UnreadableUpload(ValueError):
    pass


def sniff(data: bytes) -> str | None:
    if data.startswith(b"%PDF"):
        return PDF
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"II*\x00") or data.startswith(b"MM\x00*"):
        return "image/tiff"
    return None


def validate_upload(data: bytes, max_pages: int) -> str:
    """The media type of an upload, or a sentence saying why it cannot be read."""
    kind = sniff(data)
    if kind is None:
        raise UnreadableUpload("This file is not a PDF or an image Sheeets can read.")
    if kind == PDF:
        try:
            with fitz.open(stream=data, filetype="pdf") as doc:
                pages = doc.page_count
                if pages:
                    doc.load_page(pages - 1).get_text()
        except Exception:
            raise UnreadableUpload("This PDF is damaged and cannot be opened.") from None
        if pages == 0:
            raise UnreadableUpload("This PDF has no pages.")
        if pages > max_pages:
            raise UnreadableUpload(f"This file has {pages} pages; the limit is {max_pages}.")
    else:
        try:
            with Image.open(io.BytesIO(data)) as image:
                image.verify()
        except Exception:
            raise UnreadableUpload("This image is damaged and cannot be opened.") from None
    return kind


def scan_pages(path: Path, media_type: str) -> int:
    if media_type == PDF:
        with fitz.open(path) as doc:
            return doc.page_count
    return 1


def scan_page_png(path: Path, media_type: str, page: int, width: int = 1600) -> bytes:
    """One page of an upload (1-based) as a PNG `width` pixels wide."""
    if media_type == PDF:
        with fitz.open(path) as doc:
            if not 1 <= page <= doc.page_count:
                raise IndexError(page)
            sheet = doc.load_page(page - 1)
            zoom = width / sheet.rect.width
            pixmap = sheet.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
            image = Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples)
            if image.width != width:
                image = image.resize((width, round(image.height * width / image.width)))
    else:
        if page != 1:
            raise IndexError(page)
        with Image.open(path) as source:
            image = source.convert("RGB")
            image = image.resize((width, round(image.height * width / image.width)))
    out = io.BytesIO()
    image.save(out, "PNG", optimize=True)
    return out.getvalue()


def scan_page_size(path: Path, media_type: str, page: int, dpi: float = 300.0
                   ) -> tuple[float, float]:
    """The size in pixels of the image the engines are given of one page of
    an upload (1-based): a PDF page rendered at `dpi` (what `transcribe`
    renders the first engine's page at), an image as it is.  The boxes of
    what the first engine detected are in these pixels."""
    if media_type == PDF:
        with fitz.open(path) as doc:
            if not 1 <= page <= doc.page_count:
                raise IndexError(page)
            rect = doc.load_page(page - 1).rect
            return rect.width * dpi / 72.0, rect.height * dpi / 72.0
    if page != 1:
        raise IndexError(page)
    with Image.open(path) as source:
        return float(source.width), float(source.height)


def toolkit(page_width_px: int = 2100, page_height_px: int = 2970):
    """A Verovio toolkit set up the way every reading is drawn."""
    import os

    import verovio

    # Off the main thread (every FastAPI request) the toolkit cannot find its
    # fonts by itself and draws nothing ("font resources are not available"),
    # so it is created without them and pointed at the package's data.
    made = verovio.toolkit(False)
    made.setResourcePath(os.path.join(os.path.dirname(verovio.__file__), "data"))
    made.setOptions({
        "pageWidth": page_width_px,
        "pageHeight": page_height_px,
        "adjustPageHeight": False,
        # The reading's own line breaks, with pages made as they fill.  With
        # "encoded" every line went on the one page and the last ones were
        # drawn off its bottom edge, out of sight.  With "line" a page whose
        # breaks could not be counted back (Copisteria writes none) became
        # one unreadable line, so "smart": every break the file has is kept
        # (threshold 0) and a line that would overflow is broken as well.
        "breaks": "smart",
        "breaksSmartSb": 0,
        "svgAdditionalAttribute": ["measure@n"],
        "footer": "none",
    })
    return made


def score_pages_svg(musicxml: Path, page_width_px: int = 2100,
                    page_height_px: int = 2970) -> list[str]:
    """The reading as SVG pages, measures tagged with their printed number."""
    return draw_pages(Path(musicxml).read_text(encoding="utf-8"), page_width_px, page_height_px)


_NOTE = {"whole": "\U0001d15d", "half": "\U0001d15e", "quarter": "\u2669",
         "eighth": "\u266a", "16th": "\U0001d161"}


def for_verovio(musicxml: str) -> str:
    """The file as Verovio has to be handed it to draw what it says.  The
    copy that is drawn; never the file.  Measured on Verovio 6.4.1:

    *   **What stands over a multi-bar rest.**  Reading a bar, it stops at
        the `<attributes>` that holds `<multiple-rest>` and reads nothing
        after it, so a tempo, a rehearsal letter, a dynamic or a movement's
        heading in the first bar of a multi-bar rest was not drawn at all,
        nor a change of time or clef stated in the same `<attributes>`.  A
        percussion part changes tempo over its rests more often than over
        its notes.  What comes before that element is read, so the
        `<measure-style>` is given an `<attributes>` of its own after the
        bar's directions.
    *   **Words round a metronome mark.**  It draws a direction's words
        first and its metronome mark after them whatever their order, with
        no space between: "c. (note) = 34 (in 8)" came out "c.(in 8)(note) =
        34".  Words before the mark are given a space; a mark with words
        after it is written out as words, its note as the character.
    """
    if "<multiple-rest" not in musicxml and "<metronome" not in musicxml:
        return musicxml
    root = ET.fromstring(musicxml)
    changed = False
    for measure in root.iter("measure"):
        for node in measure.findall("direction"):
            kinds = node.findall("direction-type")
            marks = [k for k, kind in enumerate(kinds) if kind.find("metronome") is not None]
            if len(marks) != 1 or len(kinds) == 1:
                continue
            at = marks[0]
            if any(kind.find("words") is None for k, kind in enumerate(kinds) if k != at):
                continue
            if at == len(kinds) - 1:
                for kind in kinds[:at]:
                    last = kind.find("words")
                    if last.text and not last.text.endswith(" "):
                        last.text += " "
                        last.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
                        changed = True
                continue
            mark = kinds[at].find("metronome")
            note = _NOTE.get((mark.findtext("beat-unit") or "").strip())
            if note is None or mark.find("per-minute") is None:
                continue
            said = [(kind.find("words").text or "").strip() if k != at else
                    f"{note}{'.' if mark.find('beat-unit-dot') is not None else ''} = "
                    f"{(mark.findtext('per-minute') or '').strip()}"
                    for k, kind in enumerate(kinds)]
            keep = kinds[0 if at else 1]
            keep.find("words").text = " ".join(filter(None, said))
            for kind in kinds:
                if kind is not keep:
                    node.remove(kind)
            changed = True
        for attributes in measure.findall("attributes"):
            style = next((s for s in attributes.findall("measure-style")
                          if s.find("multiple-rest") is not None), None)
            if style is None:
                continue
            children = list(measure)
            after = children[children.index(attributes) + 1:]
            last = max((i for i, c in enumerate(after)
                        if c.tag in ("direction", "print", "barline")
                        and not (c.tag == "barline" and c.get("location", "right") == "right")),
                       default=-1)
            if last < 0 and len(attributes) == 1:
                break
            attributes.remove(style)
            alone = ET.Element("attributes")
            alone.append(style)
            measure.insert(children.index(attributes) + 1 + last + 1, alone)
            if not len(attributes):
                measure.remove(attributes)
            changed = True
            break
    return ET.tostring(root, encoding="unicode") if changed else musicxml


rests_last = for_verovio


def draw_pages(musicxml: str, page_width_px: int = 2100,
               page_height_px: int = 2970, options: dict | None = None) -> list[str]:
    """MusicXML text as SVG pages.  An `id` on a measure or a note in the
    file is kept on what is drawn, which is how the editor knows which note
    was touched."""
    made = toolkit(page_width_px, page_height_px)
    if options:
        made.setOptions(options)
    if not made.loadData(for_verovio(musicxml)):
        raise ValueError("The reading could not be drawn.")
    return [made.renderToSVG(n) for n in range(1, made.getPageCount() + 1)]
