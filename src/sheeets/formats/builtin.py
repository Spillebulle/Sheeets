"""The formats that need nothing beyond what Sheeets already drives:
MusicXML and its compressed form both ways, and out through Verovio (MEI,
MIDI, SVG, PNG, PDF) and LilyPond's `musicxml2ly`."""

from __future__ import annotations

import base64
import io
import re
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

from . import Unreadable, register_exporter, register_importer

MUSICXML = "application/vnd.recordare.musicxml+xml"
_LIMIT = 200 * 2**20   # the most a compressed file may unpack to


def checked(data: bytes) -> bytes:
    """MusicXML that can be a version: partwise, with a part that has a bar."""
    try:
        root = ET.fromstring(data)
    except ET.ParseError:
        raise Unreadable("This file is not well-formed XML.") from None
    if root.tag == "score-timewise":
        raise Unreadable("This MusicXML is written bar by bar (score-timewise). Save it part "
                         "by part (score-partwise), which is what every notation program "
                         "writes by default.")
    if root.tag != "score-partwise":
        raise Unreadable("This XML file is not MusicXML.")
    if root.find("part/measure") is None:
        raise Unreadable("This MusicXML has no bars in it.")
    return data


class MusicXML:
    name, label = "musicxml", "MusicXML"
    extensions = (".musicxml", ".xml")
    extension, media_type = ".musicxml", MUSICXML
    lossy, note = False, "The format of record: the file as Sheeets holds it."

    def available(self) -> bool:
        return True

    def sniff(self, data: bytes) -> bool:
        head = data[:4096].lstrip(b"\xef\xbb\xbf \t\r\n")
        return head.startswith(b"<") and (b"<score-partwise" in data[:65536]
                                          or b"<score-timewise" in data[:65536])

    def read(self, data: bytes) -> bytes:
        return checked(data)

    def write(self, musicxml: bytes) -> bytes:
        return musicxml


class CompressedMusicXML:
    name, label = "mxl", "Compressed MusicXML"
    extensions = (".mxl",)
    extension, media_type = ".mxl", "application/vnd.recordare.musicxml"
    lossy, note = False, "The same file, zipped: what MuseScore and Finale exchange."

    def available(self) -> bool:
        return True

    def sniff(self, data: bytes) -> bool:
        if not data.startswith(b"PK"):
            return False
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                return self._root(archive) is not None
        except zipfile.BadZipFile:
            return False

    @staticmethod
    def _root(archive: zipfile.ZipFile) -> str | None:
        names = archive.namelist()
        if "META-INF/container.xml" in names:
            try:
                container = ET.fromstring(archive.read("META-INF/container.xml"))
                for node in container.iter():
                    path = node.get("full-path") or ""
                    # A MuseScore file is a zip with a container too; its
                    # root is a .mscx, which is not MusicXML.
                    if node.tag.endswith("rootfile") and path in names \
                            and path.lower().endswith((".musicxml", ".xml")):
                        return path
            except ET.ParseError:
                pass
        return next((n for n in names if not n.startswith("META-INF/")
                     and n.lower().endswith((".musicxml", ".xml"))), None)

    def read(self, data: bytes) -> bytes:
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                root = self._root(archive)
                if root is None:
                    raise Unreadable("This compressed file holds no MusicXML.")
                if archive.getinfo(root).file_size > _LIMIT:
                    raise Unreadable("This compressed file unpacks to more than Sheeets takes.")
                return checked(archive.read(root))
        except zipfile.BadZipFile:
            raise Unreadable("This compressed MusicXML file is damaged.") from None

    def write(self, musicxml: bytes) -> bytes:
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
            # The container comes first and names the score, as the format asks.
            archive.writestr("META-INF/container.xml",
                             '<?xml version="1.0" encoding="UTF-8"?>\n<container><rootfiles>'
                             f'<rootfile full-path="score.musicxml" media-type="{MUSICXML}"/>'
                             "</rootfiles></container>")
            archive.writestr("score.musicxml", musicxml)
        return out.getvalue()


def _toolkit(musicxml: bytes):
    import os

    import verovio

    made = verovio.toolkit(False)
    made.setResourcePath(os.path.join(os.path.dirname(verovio.__file__), "data"))
    made.setOptions({"pageWidth": 2100, "pageHeight": 2970, "adjustPageHeight": False,
                     "breaks": "smart", "breaksSmartSb": 0, "footer": "none",
                     # a multi-bar rest as the viewer draws it (`server/render.options`)
                     "multiRestStyle": "block"})
    if not made.loadData(musicxml.decode("utf-8", errors="replace")):
        raise Unreadable("The file could not be laid out.")
    return made


def _has_verovio() -> bool:
    import importlib.util

    return importlib.util.find_spec("verovio") is not None


def _zipped(pages: list[bytes], extension: str) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for number, page in enumerate(pages, start=1):
            archive.writestr(f"page-{number:02d}{extension}", page)
    return out.getvalue()


class _Verovio:
    lossy = True

    def available(self) -> bool:
        return _has_verovio()


class MEI(_Verovio):
    name, label, extension, media_type = "mei", "MEI", ".mei", "application/mei+xml"
    note = ("Verovio's conversion. Notes, noteheads and rolls are kept; the file's page "
            "layout and anything Verovio does not read from MusicXML are not.")

    def write(self, musicxml: bytes) -> bytes:
        return _toolkit(musicxml).getMEI().encode("utf-8")


class MIDI(_Verovio):
    name, label, extension, media_type = "midi", "MIDI", ".mid", "audio/midi"
    note = ("For listening only: MIDI has no noteheads, rests, beams or staff positions, "
            "and a percussion line comes out as pitches, not as drums.")

    def write(self, musicxml: bytes) -> bytes:
        return base64.b64decode(_toolkit(musicxml).renderToMIDI())


class SVG(_Verovio):
    name, label, extension, media_type = "svg", "SVG pages", ".svg.zip", "application/zip"
    note = "A picture of each page as Sheeets draws it, zipped. Not a file to edit."

    def write(self, musicxml: bytes) -> bytes:
        made = _toolkit(musicxml)
        return _zipped([made.renderToSVG(n).encode("utf-8")
                        for n in range(1, made.getPageCount() + 1)], ".svg")


_INNER = re.compile(r'<svg class="definition-scale"[^>]*viewBox="0 0 (\d+) (\d+)"[^>]*>')


def _flat(svg: str) -> str:
    """Verovio's page with its inner, ten-times-finer drawing turned into a
    scaled group.  MuPDF does not apply a nested `<svg>`'s viewBox: measured
    2026-11-30, the page came out ten times too large, two noteheads filling
    the sheet."""
    outer = re.search(r'<svg width="(\d+)px"', svg)
    inner = _INNER.search(svg)
    if not outer or not inner:
        return svg
    scale = int(outer.group(1)) / int(inner.group(1))
    # Markers Verovio hides with a style MuPDF does not read.
    svg = re.sub(r'<g [^>]*class="[^"]*placeholder[^"]*">\s*<ellipse[^>]*/>\s*</g>', "", svg)
    inner = _INNER.search(svg)
    head, tail = svg[:inner.start()], svg[inner.end():]
    last = tail.rfind("</svg>", 0, tail.rfind("</svg>"))
    return (head + f'<g transform="scale({scale})" color="black" fill="black" stroke="black">'
            + tail[:last] + "</g>" + tail[last + len("</svg>"):])


def _pdf(musicxml: bytes):
    import fitz

    made = _toolkit(musicxml)
    out = fitz.open()
    for n in range(1, made.getPageCount() + 1):
        page = fitz.open(stream=_flat(made.renderToSVG(n)).encode("utf-8"), filetype="svg")
        drawn = fitz.open("pdf", page.convert_to_pdf())
        # Verovio's page is 2100 by 2970 units; on paper that is an A4 sheet.
        sheet = out.new_page(width=595, height=842)
        sheet.show_pdf_page(sheet.rect, drawn, 0)
    return out


class PDF(_Verovio):
    name, label, extension, media_type = "pdf", "PDF", ".pdf", "application/pdf"
    note = ("The pages as Sheeets draws them (Verovio), for printing or reading. The "
            "LilyPond preview made when the scan was read is a separate download.")

    def write(self, musicxml: bytes) -> bytes:
        return _pdf(musicxml).tobytes()


class PNG(_Verovio):
    name, label, extension, media_type = "png", "PNG pages", ".png.zip", "application/zip"
    note = "A picture of each page at 150 dots to the inch, zipped."

    def write(self, musicxml: bytes) -> bytes:
        return _zipped([page.get_pixmap(dpi=150).tobytes("png")
                        for page in _pdf(musicxml)], ".png")


class LilyPond:
    name, label, extension, media_type = "lilypond", "LilyPond", ".ly", "text/x-lilypond"
    lossy = True
    note = ("Written by LilyPond's own musicxml2ly. It keeps notes and rhythm; it is known "
            "to drop or mis-write some percussion noteheads and one-line staves.")

    def available(self) -> bool:
        return bool(shutil.which("musicxml2ly"))

    def write(self, musicxml: bytes) -> bytes:
        from ..engrave import _spawn

        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "score.musicxml"
            source.write_bytes(musicxml)
            target = Path(folder) / "score.ly"
            done = subprocess.run([*_spawn("musicxml2ly"), "-o", str(target), str(source)],
                                  capture_output=True, text=True, encoding="utf-8",
                                  errors="replace", timeout=300)
            if not target.exists():
                raise Unreadable("musicxml2ly could not convert this file: "
                                 + (done.stderr.strip().splitlines() or ["no reason given"])[-1])
            return _lilypond_header(target.read_bytes(), musicxml)


def _lilypond_header(ly: bytes, musicxml: bytes) -> bytes:
    """The `\\header` of a converted file, from what the MusicXML states.

    musicxml2ly guesses a header from where the credits stand on the page:
    measured on a file with every field, the part's name came out as the
    poet, the lyricist was lost, and the instrument and dedication have no
    place in its guess at all.  The file says what each is
    (`sheeets.front_matter`), so the header is written from that; where the
    file states nothing the converter's own header is left alone.
    """
    from xml.etree import ElementTree as ET

    from .. import front_matter

    try:
        tree = ET.ElementTree(ET.fromstring(musicxml))
    except ET.ParseError:
        return ly
    stated, shown = front_matter.fields(tree), front_matter.printed(tree)
    if not stated:
        return ly
    names = (("dedication", "dedication"), ("title", "title"), ("subtitle", "subtitle"),
             ("composer", "composer"), ("arranger", "arranger"), ("poet", "lyricist"),
             ("instrument", "part"), ("copyright", "rights"))
    lines = []
    for key, role in names:
        # a name as the page prints it ("arr. J. Smith"), which is what a header shows
        value = shown.get(role) or stated.get(role)
        if value:
            quoted = value.replace("\\", "\\\\").replace('"', '\\"')
            lines.append(f'    {key} = "{quoted}"')
    text = ly.decode("utf-8", errors="replace")
    start = text.find("\\header {")
    end = text.find("}", start) if start >= 0 else -1
    block = "\\header {\n" + "\n".join(lines) + "\n    }"
    if start >= 0 and end > start and "{" not in text[start + 9:end]:
        text = text[:start] + block + text[end + 1:]
    else:
        at = text.find("\n", text.find("\\version")) + 1
        text = text[:at] + block + "\n" + text[at:]
    return text.encode("utf-8")


register_importer(MusicXML())
register_importer(CompressedMusicXML())
for _format in (MusicXML(), CompressedMusicXML(), MEI(), MIDI(), PDF(), SVG(), PNG(), LilyPond()):
    register_exporter(_format)
