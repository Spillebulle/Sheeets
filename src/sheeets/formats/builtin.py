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


def _pages(musicxml: bytes) -> list[str]:
    """The pages as a player sees them on an upright sheet with nothing set
    (`viewer.Print`, profile "page"): the same drawing, every sign Sheeets
    draws itself included.  A toolkit of the export's own drew a sign over
    four bars as Verovio's two-bar sign after empty bars (the owner,
    2026-12-20), and none of the view's other repairs."""
    from ..server import viewer

    try:
        tree = ET.ElementTree(ET.fromstring(musicxml))
        return viewer.Print.of("page").pages(tree, "")
    except (ET.ParseError, ValueError) as exc:
        raise Unreadable("The file could not be laid out.") from exc


class SVG(_Verovio):
    name, label, extension, media_type = "svg", "SVG pages", ".svg.zip", "application/zip"
    note = "A picture of each page as Sheeets draws it, zipped. Not a file to edit."

    def write(self, musicxml: bytes, pages: list[str] | None = None) -> bytes:
        return _zipped([svg.encode("utf-8") for svg in pages or _pages(musicxml)], ".svg")


_INNER = re.compile(r'<svg class="definition-scale"([^>]*?) viewBox="0 0 ([\d.]+) ([\d.]+)"[^>]*>')
_PLACEHOLDER = re.compile(r'<g [^>]*class="[^"]*\bplaceholder\b[^"]*"[^>]*>.*?</g>', re.S)
_TEXT = re.compile(r"<text\b(?:[^>/]|/(?!>))*>.*?</text>", re.S)
_GAP = re.compile(r">\s+<")
# An element given a line's width and no colour of its own.
# The notes of a tempo mark as Verovio writes them, in its music font's
# metronome range (SMuFL), and the same notes in Unicode: MuPDF has no Leipzig
# and drew nothing, so a real part's tempos came out "= 90" (2026-12-20).
_TEMPO_NOTES = {0xECA2: "\U0001D15D", 0xECA3: "\U0001D15E", 0xECA4: "\U0001D15E",
                0xECA5: "\u2669", 0xECA6: "\u2669", 0xECA7: "\u266A", 0xECA8: "\u266A",
                0xECA9: "\U0001D161", 0xECAA: "\U0001D161", 0xECAB: "\U0001D162",
                0xECAC: "\U0001D162", 0xECB7: "."}
# A Unicode note in MuPDF's own font is smaller than Leipzig's at the same
# size: at 1.45 times it stands as tall as the browser draws Leipzig's
# (measured in Edge against a tempo mark, 2026-12-20).
_MUSIC_SIZE = 1.45
_MUSIC_TEXT = re.compile(r'<tspan font-family="Leipzig" font-size="([\d.]+)px">([^<]*)</tspan>')
# What Verovio's stylesheet sets of its words (and Play's page repeats):
# a tempo, an ending, a fingering and a rehearsal mark bold; words, dynamics
# and bar numbers italic; an instrument's name plain.
_CLASS_FONT = [(re.compile(r'<g ((?:[^>]*?\s)?class="(?:[^"]*\s)?(?:%s)(?:\s[^"]*)?")' % names), attr)
               for names, attr in (("tempo|ending|fing|reh", 'font-weight="bold"'),
                                   ("dir|dynam|mNum", 'font-style="italic"'),
                                   ("label", 'font-weight="normal"'))]
_WIDTH = re.compile(r'<(?!text\b)(\w+)\b((?:(?!\sstroke=)[^>])*?\sstroke-width="[^"]*"(?:(?!\sstroke=)[^>])*)(/?)>')


def _flat(svg: str, ink: str = "black") -> str:
    """A drawn page as MuPDF draws it as a browser does.  What MuPDF does
    differently, each seen on an exported page:

    - a nested `<svg>` is not scaled by its viewBox: the page came out ten
      times too large, two noteheads filling the sheet (2026-11-30);
    - the page's `<style>` and `currentColor` are not read: the style
      strokes every path and hides the placeholders (ellipses where a
      system starts, drawn as dots), and stems and barlines are
      `currentColor`;
    - a `<text>` stroked, or holding white space between its spans at font
      size 0, is drawn twice (`stress.flat`);
    - the style's bold tempo and italic words are lost with it: they are
      written on their groups (`_CLASS_FONT`).

    The style strokes every path, glyphs too, with a line a tenth of a
    pixel wide: nothing in a browser, but a PDF viewer draws no line
    thinner than a pixel of the screen, so zoomed out every sign and letter
    gained a pixel all round and the page looked bold (the owner,
    2026-12-20).  So only what Verovio gives a width is stroked.

    `ink` is the music's colour: white on Play's night paper."""
    inner = _INNER.search(svg)
    outer = re.search(r'<svg\b[^>]*?\swidth="([\d.]+)px"', svg)
    if not outer or not inner:
        return svg
    scale = float(outer.group(1)) / float(inner.group(2))
    svg = (svg[:inner.start()] + f'<g transform="scale({scale:g})" color="{ink}" fill="{ink}" '
           f'stroke="none"{inner.group(1)}>' + svg[inner.end():])
    last = svg.rfind("</svg>")
    end = svg.rfind("</svg>", 0, last)
    svg = svg[:end] + "</g>" + svg[end + len("</svg>"):]
    svg = _PLACEHOLDER.sub("", svg)
    svg = _TEXT.sub(lambda m: _GAP.sub("><", m.group(0)).replace(' font-size="0px"', ""), svg)
    svg = _MUSIC_TEXT.sub(_as_unicode, svg)
    for found, attr in _CLASS_FONT:
        svg = _on_texts(svg, found, attr)
    svg = _WIDTH.sub(lambda m: f'<{m.group(1)} stroke="{ink}"{m.group(2)}{m.group(3)}>', svg)
    return svg.replace("currentColor", ink)


_G = re.compile(r"<g\b|</g>")


def _on_texts(svg: str, group: re.Pattern, attr: str) -> str:
    """`attr` written on every `<text>` inside each group `group` finds:
    MuPDF takes a font's weight or slant from the text itself, never from a
    group round it (measured 2026-12-20)."""
    name = attr.split("=")[0]
    out, at = [], 0
    for found in group.finditer(svg):
        if found.start() < at:
            continue                        # inside a group already done
        depth, end = 0, len(svg)
        for tag in _G.finditer(svg, found.start()):
            depth += 1 if tag.group(0) == "<g" else -1
            if depth == 0:
                end = tag.end()
                break
        inside = svg[found.start():end]
        inside = re.sub(r"<text\b(?![^>]*\s%s=)" % re.escape(name), f"<text {attr}", inside)
        out += [svg[at:found.start()], inside]
        at = end
    return "".join(out) + svg[at:]


def _as_unicode(found: re.Match) -> str:
    text = found.group(2)
    if not text.strip() or any(ord(c) not in _TEMPO_NOTES for c in text if not c.isspace()):
        return found.group(0)
    size = float(found.group(1)) * _MUSIC_SIZE
    return (f'<tspan font-size="{size:g}px">'
            + "".join(_TEMPO_NOTES.get(ord(c), c) for c in text) + "</tspan>")


def _pdf(musicxml: bytes, pages: list[str] | None = None):
    import fitz

    out = fitz.open()
    for svg in pages or _pages(musicxml):
        page = fitz.open(stream=_flat(svg).encode("utf-8"), filetype="svg")
        drawn = fitz.open("pdf", page.convert_to_pdf())
        # The page is drawn 2100 by 2970; on paper that is an A4 sheet.
        sheet = out.new_page(width=595, height=842)
        sheet.show_pdf_page(sheet.rect, drawn, 0)
    return out


class PDF(_Verovio):
    name, label, extension, media_type = "pdf", "PDF", ".pdf", "application/pdf"
    note = ("The pages as Play shows them, with your markings, on white paper. The "
            "LilyPond preview made when the scan was read is a separate download.")

    def write(self, musicxml: bytes, pages: list[str] | None = None) -> bytes:
        return _pdf(musicxml, pages).tobytes(garbage=3, deflate=True)


class PNG(_Verovio):
    name, label, extension, media_type = "png", "PNG pages", ".png.zip", "application/zip"
    note = "A picture of each page at 150 dots to the inch, zipped."

    def write(self, musicxml: bytes, pages: list[str] | None = None) -> bytes:
        return _zipped([page.get_pixmap(dpi=150).tobytes("png")
                        for page in _pdf(musicxml, pages)], ".png")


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
