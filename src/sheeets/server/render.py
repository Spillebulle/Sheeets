"""Pictures for the review screen, and the check every upload passes first.

A file is judged by its first bytes, never its name.  The reading is drawn by
Verovio with each measure tagged with its printed number (`data-n`), which is
what a doubt names, so the screen can outline the bar a doubt is about.
"""

from __future__ import annotations

import bisect
import copy
import io
import math
import re
import threading
from pathlib import Path
from xml.etree import ElementTree as ET

import fitz
from PIL import Image

from .. import breaks, edits, score_xml, sounding, staff_text, streams

PDF = "application/pdf"
# Part of the cache key for drawn pages: change it when the drawing changes,
# or every reading already drawn keeps the old pictures.
LAYOUT = "25"         # 25: a sign over bars written out drawn as a sign where the bars before are held under a sign; 24: a sign over any number of bars drawn with as many slashes; 23: a sign over bars that are under a sign themselves drawn as a sign; 22: no line begins inside a sign over several bars, and no clef drawn that changes nothing; 21: what is written in a bar of rest drawn at its start; 20: a line start inside a joined rest moved out of it, chosen lines and pages; 19: let ring drawn to the end of its bar; 18: a circled cross the width of a black head; 17: triangle and square noteheads drawn as their shapes


# ------------------------------------------------------ drawing in processes
#
# Verovio holds Python's lock for as long as it lays a score out, and while it
# did nothing else on the server was answered: a request of 0.1 s took 1.8
# behind one drawing (2026-12-02).  So the server draws in processes of its
# own (`draw_apart`, called by `sheeets serve`); anything else draws here.
#
# That left the work around the engraver in the server's own process: a whole
# version laid out for the viewer (the file dressed, every page's bar boxes
# read back out of its SVG) and the times a version sounds at.  After a
# release that changed `LAYOUT` every device asked for every piece again and
# the server answered its health check in 3.5 to 6.8 s for ten minutes
# (2026-12-11).  So whole layouts and other long answers that depend only on
# a version's files go to processes of their own too (`lay_out_apart`),
# apart from the ones that draw one page for the editor, which then never
# waits behind them.


def _with_its_server() -> None:
    """Run in each process as it starts: it ends when the server is gone, also
    when the server was killed and could tell nobody.  Without this they
    stayed for good on Windows: 30 of them, 17 GB, after a day of test
    servers (2027-01-01)."""
    import multiprocessing
    import os

    server = multiprocessing.parent_process()

    def watch() -> None:
        server.join()
        os._exit(0)

    if server is not None:
        threading.Thread(target=watch, daemon=True, name="with its server").start()


class Apart:
    """Work done in processes of their own, started when first needed.  The
    work is a function at the top of a module and its arguments plain values:
    they cross to the other process by pickling."""

    def __init__(self) -> None:
        self.processes = 0
        self.pool = None
        self.lock = threading.Lock()

    def start(self, processes: int, warm=None) -> None:
        """This many processes from now on (0: the work is done in the caller)."""
        with self.lock:
            if self.pool is not None:
                self.pool.shutdown(wait=False, cancel_futures=True)
            self.processes, self.pool = processes, None
        if warm is not None:
            for _ in range(processes):
                self._executor().submit(warm)

    def _executor(self):
        import multiprocessing
        from concurrent.futures import ProcessPoolExecutor

        with self.lock:
            if self.pool is None:
                # spawn: the server has threads, which a forked child cannot use
                self.pool = ProcessPoolExecutor(self.processes,
                                                mp_context=multiprocessing.get_context("spawn"),
                                                initializer=_with_its_server)
            return self.pool

    def run(self, work, *args):
        if not self.processes:
            return work(*args)
        from concurrent.futures.process import BrokenProcessPool

        for again in (True, False):
            pool = self._executor()
            try:
                return pool.submit(work, *args).result()
            except BrokenProcessPool:       # the engraver crashed, on this score or another's
                with self.lock:
                    if self.pool is pool:
                        self.pool = None
                if not again:
                    raise ValueError("The reading could not be drawn.") from None


_drawing = Apart()      # pages drawn by Verovio: one for the editor, or any
_laying = Apart()       # a whole version laid out, and other long answers


def draw_apart(processes: int) -> None:
    """Draw in this many processes from now on (0: in this one), and start them."""
    _drawing.start(processes, toolkit)


def lay_out_apart(processes: int, warm=None) -> None:
    """Lay whole versions out in this many processes from now on (0: in the
    one that asks, which still draws with `draw_apart`'s), and start them,
    each doing `warm` first (`toolkit` where none is given)."""
    _laying.start(processes, warm or toolkit)


def lay_out(work, *args):
    """`work(*args)` in a laying-out process, or here where there are none.
    In that process `draw_pages` draws in the same process."""
    return _laying.run(work, *args)


def _elsewhere(work, *args):
    return _drawing.run(work, *args)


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
    image.save(out, "PNG", compress_level=6)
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


def options(page_width_px: int = 2100, page_height_px: int = 2970) -> dict:
    """What Verovio is told, the way every reading is drawn."""
    return {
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
        # A multi-bar rest of any length is a bar with its number over it.
        # Verovio's own "auto" drew two to four bars as the old rest signs and
        # more as the bar, so one part had both; the signs are a choice of the
        # player's (`viewer.Print.reststyle`).
        "multiRestStyle": "block",
    }


_options = options


def toolkit(page_width_px: int = 2100, page_height_px: int = 2970):
    """A Verovio toolkit set up that way."""
    import os

    import verovio

    # Off the main thread (every FastAPI request) the toolkit cannot find its
    # fonts by itself and draws nothing ("font resources are not available"),
    # so it is created without them and pointed at the package's data.
    # Its warnings (a beam with little room, a bar inside a rest that is on no
    # page) are nothing anybody can act on.
    verovio.enableLog(verovio.LOG_ERROR)
    made = verovio.toolkit(False)
    made.setResourcePath(os.path.join(os.path.dirname(verovio.__file__), "data"))
    made.setOptions(options(page_width_px, page_height_px))
    return made


def score_pages_svg(musicxml: Path, page_width_px: int = 2100, page_height_px: int = 2970,
                    dress=lambda tree: tree) -> list[str]:
    """The reading as SVG pages, measures tagged with their printed number and
    with their place in the file (`m-0-12`: the first part's thirteenth).
    `dress` is what is done to the head of the page (`viewer.as_on_the_stand`)."""
    root = dress(ET.parse(musicxml)).getroot()
    for p, part in enumerate(root.findall("part")):
        for m, measure in enumerate(part.findall("measure")):
            measure.set("id", f"m-{p}-{m}")
    return draw_pages(ET.tostring(root, encoding="unicode"), page_width_px, page_height_px)


_NOTE = {"whole": "\U0001d15d", "half": "\U0001d15e", "quarter": "\u2669",
         "eighth": "\u266a", "16th": "\U0001d161"}


_WIDE = {c: w for chars, w in (("iljtfrI.,:;'!()[] \u00a0", 0.3), ("mwMW\u2669", 0.78),
                              ("ABCDEFGHKLNOPQRSTUVXYZ&=", 0.68)) for c in chars}
_SPACE = "\u00a0"


def _width(text: str) -> float:
    """About how wide the engraver's text font sets this, in its size."""
    return sum(_WIDE.get(c, 0.48) for c in text)


def _words_over(measure: ET.Element, node: ET.Element) -> bool:
    """Whether words stand over this direction at the same place of the bar."""
    children = list(measure)
    for later in children[children.index(node) + 1:]:
        if later.tag in ("backup", "forward") or (
                later.tag == "note" and later.find("grace") is None):
            return False
        if (later.tag == "direction" and later.get("placement") == node.get("placement") == "above"
                and later.findtext("staff") == node.findtext("staff")
                and later.find("direction-type/words") is not None):
            return True
    return False


def in_order(measure: ET.Element) -> bool:
    """Texts that stand on one another over one place of a bar, a short one
    made wider with spaces that do not show.

    Verovio sets each text down as far as it will go, so a short one falls
    past a long one: over a two-bar rest "Grave" came to stand beside the
    figure, under the four lines it is printed on top of.  Half the width of
    the lowest one is enough for that; all of it lifted the words of the next
    bar over the whole pile.  The file has them from the staff upwards."""
    changed = False
    under: dict[str, float] = {}         # how wide a text over this place has to be
    for node in measure:
        if node.tag == "note" or node.tag in ("backup", "forward"):
            under.clear()
        if node.tag != "direction" or node.get("placement") != "above":
            continue
        words = node.findall("direction-type/words")
        lines = node.findall("direction-type/dashes")      # the one after a "rit."
        if not words or len(words) + len(lines) != len(node.findall("direction-type")):
            continue
        staff = node.findtext("staff") or "1"
        wide = sum(_width(w.text or "") for w in words)
        if staff in under and wide < under[staff]:
            last = words[-1]
            more = math.ceil((under[staff] - wide) / _WIDE[_SPACE])
            last.text = (last.text or "") + _SPACE * more
            changed = True
        under.setdefault(staff, 0.5 * wide)
    return changed


def broken_rests(root: ET.Element) -> bool:
    """A multi-bar rest broken before a bar of it that has something printed
    over or under it, and round a bar with a fermata, as a page is engraved.
    A bar inside such a rest is not drawn, so what stands there was nowhere
    on the page.  In every part at once: Verovio draws their bars together.
    Returns whether anything changed."""
    parts = [part.findall("measure") for part in root.findall("part")]
    breaks: set[int] = set()
    for measures in parts:
        for at, measure in enumerate(measures):
            if measure.find("direction/direction-type") is not None:
                breaks.add(at)
            if measure.find("note/notations/fermata") is not None:
                breaks |= {at, at + 1}
    changed = False
    for measures in parts:
        for at, measure in enumerate(measures):
            for attributes in measure.findall("attributes"):
                style = attributes.find("measure-style/multiple-rest/..")
                said = (style.findtext("multiple-rest") or "").strip() if style is not None else ""
                if not said.isdigit():
                    continue
                end = min(at + int(said), len(measures))
                starts = [at, *sorted(b for b in breaks if at < b < end)]
                if len(starts) == 1:
                    continue
                changed = True
                attributes.remove(style)
                for first, after in zip(starts, [*starts[1:], end]):
                    if after - first < 2:
                        # The bars inside such a rest are written with rests
                        # that are not to be printed; this one is printed.
                        for note in measures[first].findall("note"):
                            if note.find("rest") is not None:
                                note.attrib.pop("print-object", None)
                        continue
                    alone = ET.Element("attributes")
                    new = ET.SubElement(ET.SubElement(alone, "measure-style"), "multiple-rest")
                    new.text = str(after - first)
                    into = measures[first]
                    note = next((k for k, c in enumerate(into) if c.tag == "note"), len(into))
                    into.insert(note, alone)
                if not len(attributes):
                    measure.remove(attributes)
                break
    return changed


def lines_over_rests(root: ET.Element) -> bool:
    """The dashed line after a "rall." over a multi-bar rest, ended in the
    first bar of the rest.

    The file ends it at the head of the bar after the rest, and Verovio counts
    the bars between by the file's, where it draws the rest as one: the line
    was looked for two bars further on and not drawn.  The end of the one bar
    it draws is the same place.  A line that goes on past such a rest into
    later bars is not drawn; its words are."""
    changed = False
    for part in root.findall("part"):
        measures = part.findall("measure")
        begun = False
        for at, measure in enumerate(measures):
            said = (measure.findtext("attributes/measure-style/multiple-rest") or "").strip()
            lines = [mark.get("type") for mark in measure.iter("dashes")]
            begun = begun or "start" in lines
            after = measures[at + int(said)] if said.isdigit()                 and at + int(said) < len(measures) else None
            if begun and after is not None and int(said) > 1 and "stop" not in lines:
                for child in list(after):
                    if child.tag in ("note", "backup", "forward"):
                        break
                    if child.tag == "direction" and staff_text.is_end(child):
                        after.remove(child)
                        measure.insert(next((k for k, c in enumerate(measure) if c.tag == "barline"
                                             and c.get("location", "right") == "right"),
                                            len(measure)), child)
                        begun, changed = False, True
            if "stop" in lines and lines[-1] == "stop":
                begun = False
    return changed


def without_lines_undrawn(made, music: str, pages: list[str]) -> str | None:
    """The score without the dashed lines Verovio had no room for, or None
    where each was drawn.

    A line with no room after its words takes their place from them as well:
    "poco rall." over one bar of rest was drawn through the new tempo in the
    next bar, where without its line it stands under it."""
    if '<dashes' not in music:
        return None
    ids = [found.group(1) for found in re.finditer(
        r'<(?:dir|tempo)\b[^>]*?xml:id="([^"]+)"[^>]*?extender="true"', made.getMEI())]
    drawn = "".join(pages)
    tree = ET.ElementTree(ET.fromstring(music))
    starts = [(at, group, node) for part in tree.getroot().findall("part")
              for at, measure in enumerate(part.findall("measure"))
              for node in measure.findall("direction") for group in node.findall("direction-type")
              if any(mark.get("type") == "start" for mark in group.findall("dashes"))]
    starts.sort(key=lambda one: one[0])             # as Verovio holds them, bar by bar
    if len(ids) != len(starts):
        return None
    undrawn = [one for one, name in zip(starts, ids) if not any(
        "<rect" in drawn[found.end():drawn.find("<g", found.end())]
        for found in re.finditer(rf'<g [^>]*id="{re.escape(name)}"', drawn))]
    if not undrawn:
        return None
    for _at, group, node in undrawn:
        node.remove(group)
    staff_text.mend_lines(tree)
    return ET.tostring(tree.getroot(), encoding="unicode")


def said_repeats(root: ET.Element) -> bool:
    """A sign that repeats several bars, said in words over its first bar:
    what is left where the sign itself cannot be drawn (`repeats_apart`).

    Verovio has a sign for one bar and for two, and drew the owner's four-bar
    sign as three empty bars and a one-bar sign, which is other music."""
    changed = False
    for part in root.iter("part"):
        inside = False
        for measure in part.findall("measure"):
            for attributes in measure.findall("attributes"):
                for style in attributes.findall("measure-style"):
                    sign = style.find("measure-repeat")
                    if sign is None:
                        continue
                    count = (sign.text or "").strip()
                    if sign.get("type") == "start" and count.isdigit() and int(count) > 1:
                        inside = True
                        said = ET.Element("direction", placement="above")
                        words = ET.SubElement(ET.SubElement(said, "direction-type"), "words",
                                              {"font-weight": "bold"})
                        words.text = f"Repeat the last {count} bars"
                        measure.insert(list(measure).index(attributes) + 1, said)
                    elif not (inside and sign.get("type") == "stop"):
                        continue
                    else:
                        inside = False
                    style.remove(sign)
                    if not len(style):
                        attributes.remove(style)
                    changed = True
    return changed


_KEYED = re.compile(r"<fifths>\s*-?[1-9]")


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
    *   **What stands inside one**: `broken_rests`.
    *   **A dashed line over one**: `lines_over_rests`.
    *   **Words round a metronome mark.**  It draws a direction's words
        first and its metronome mark after them whatever their order, with
        no space between: "c. (note) = 34 (in 8)" came out "c.(in 8)(note) =
        34".  Words before the mark are given a space; a mark with words
        after it is written out as words, its note as the character.
    *   **Texts over one another**: `in_order`.
    *   **A note's sign**: `signs_heard`.
    *   **A metronome mark under other words.**  It stacks tempos outside
        every other text of the bar: "Allegro" over "Con Fuoco (note) = 130"
        came out the other way round.  Such a mark is written out as words
        too, so that the two are the same to it and stack as the file has
        them, the nearer to the staff first.
    """
    signed = _signed(musicxml)
    staves = _staves_wanted(musicxml)
    if not (staves or _for_verovio_wanted(musicxml, signed)):
        return musicxml
    root = ET.fromstring(musicxml)
    return ET.tostring(root, encoding="unicode") if _for_verovio(root, signed, staves) else musicxml


_STAVES = re.compile(r"<staves>\s*(\d+)")


def _lone_grace(musicxml: str) -> bool:
    """A grace note marked as a chord straight after a `</backup>`
    (`score_xml.lone_grace_chords`), looked for from each grace note: a
    pattern over the whole text took 6 ms on a reading of 860 kB."""
    at = musicxml.find("<grace")
    while at != -1:
        note = musicxml.rfind("<note", 0, at)
        after = musicxml.find(">", at) + 1
        if (musicxml[max(0, note - 60):note].rstrip().endswith("</backup>")
                and musicxml[after:after + 60].lstrip().startswith("<chord")):
            return True
        at = musicxml.find("<grace", after)
    return False


def _staves_wanted(musicxml: str) -> bool:
    """Whether a part may state its staves anywhere but its first bar, or
    name a staff it never states (`score_xml.declare_staves`): Verovio 6.4.1
    crashes the process on either (2026-12-19).  Or holds a grace note that
    is a chord with nothing, which it leaves out of the drawing
    (`score_xml.lone_grace_chords`).  Asked of the text, not the tree,
    because nearly every file has none of them: a `<staves>` after a
    `</measure>` of its own part, a staff above the most stated, a grace
    note with `<chord/>` straight after a `</backup>`.  1.3 ms on a reading
    of 860 kB and 8 ms on one of 3.7 MB, in CPython (2026-12-20)."""
    if _lone_grace(musicxml):
        return True
    found = list(_STAVES.finditer(musicxml))
    most = max((int(m.group(1)) for m in found), default=1)
    if f"<staff>{most + 1}<" in musicxml:
        return True
    for m in found:
        part = musicxml.rfind("<part ", 0, m.start())
        if musicxml.find("</measure>", part, m.start()) != -1:
            return True
    return False


def _signed(musicxml: str) -> bool:
    return "<alter" in musicxml or _KEYED.search(musicxml) is not None


def _for_verovio_wanted(musicxml: str, signed: bool) -> bool:
    return signed or any(tag in musicxml for tag in ("<multiple-rest", "<metronome", "<measure-repeat"))


def _for_verovio(root: ET.Element, signed: bool, staves: bool = False) -> bool:
    """`for_verovio` on the file as a tree; whether anything changed (and
    nothing is changed where it says not).  `staves`: the part's staves are
    stated in its first bar first (`_staves_wanted`)."""
    changed = staves and bool(score_xml.declare_staves(ET.ElementTree(root)))
    changed = staves and bool(score_xml.lone_grace_chords(root)) or changed
    changed = signed and signs_heard(root) or changed
    changed = said_repeats(root) or changed
    changed = lines_over_rests(root) or changed
    changed = broken_rests(root) or changed
    changed = breaks.off_rests(root) or changed
    for measure in root.iter("measure"):
        for node in measure.findall("direction"):
            kinds = [kind for kind in node.findall("direction-type")
                     if kind.find("dashes") is None]
            marks = [k for k, kind in enumerate(kinds) if kind.find("metronome") is not None]
            under = len(marks) == 1 and _words_over(measure, node)
            if len(marks) != 1 or (len(kinds) == 1 and not under):
                continue
            at = marks[0]
            if any(kind.find("words") is None for k, kind in enumerate(kinds) if k != at):
                continue
            if at == len(kinds) - 1 and not under:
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
            if len(kinds) == 1:
                bold = mark.get("font-weight", "bold")
                ET.SubElement(kinds[0], "words", {"font-weight": bold, "font-style": "normal"})
                kinds[0].remove(mark)
            keep = kinds[0 if at or len(kinds) == 1 else 1]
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
        changed = in_order(measure) or changed
    return changed


rests_last = for_verovio


# A staff that changes to one line in the middle of a piece.
#
# Verovio 6.4.1 takes the number of lines a staff has from the first
# `<staff-details>` of the part and draws every bar of the piece with it.  A
# later one is not read from MusicXML, and a `<staffDef lines="1">` in a later
# `<scoreDef>` of its own format changes nothing either, at the head of a line
# or inside it (tried both, 2026-12-02).  So the bars are drawn on five lines
# with their notes on the middle one, and four lines are taken off the picture.
_SVG = "{http://www.w3.org/2000/svg}"
_STEPS = "CDEFGAB"
_STAFF_LINE = re.compile(r"^M\s*(-?[\d.]+)[ ,]+(-?[\d.]+)\s*L\s*(-?[\d.]+)[ ,]+(-?[\d.]+)$")
_ONE_LINE_ID = "one-line-"


def _up(step: ET.Element | None, octave: ET.Element | None, by: int) -> None:
    if step is None or octave is None or (step.text or "").strip() not in _STEPS:
        return
    at = int(octave.text) * 7 + _STEPS.index(step.text.strip()) + by
    step.text, octave.text = _STEPS[at % 7], str(at // 7)


def _on_five(note: ET.Element) -> None:
    """A note or rest written for a staff of one line (which is E4 under the
    clef it stands under), placed as far from the middle line of five."""
    rest = note.find("rest")
    if rest is not None:
        if rest.find("display-step") is None:
            # A whole rest hangs from the one line there is; from the fourth
            # line, where five have it, it would hang from nothing.
            if rest.get("measure") == "yes" or note.findtext("type") in (None, "whole"):
                ET.SubElement(rest, "display-step").text = "B"
                ET.SubElement(rest, "display-octave").text = "4"
        else:
            _up(rest.find("display-step"), rest.find("display-octave"), 4)
        return
    for tag, step, octave in (("pitch", "step", "octave"),
                              ("unpitched", "display-step", "display-octave")):
        node = note.find(tag)
        if node is not None:
            _up(node.find(step), node.find(octave), 4)


def five_for_one(musicxml: str) -> tuple[str, dict[str, set[int]]]:
    """The file with every bar on five lines where a staff of it changes to
    one or back, and which bars those are: {the id of the bar as it will be
    drawn: the staves of the system, counted from 0}.  A part on one line
    from its first bar to its last is drawn rightly as it is, and a file with
    no such change comes back untouched."""
    if "<staff-lines>" not in musicxml:
        return musicxml, {}
    root = ET.fromstring(musicxml)
    found, _changed = _five_for_one(root)
    return (ET.tostring(root, encoding="unicode"), found) if found else (musicxml, {})


# On the root of a file cut from a page (`viewer.Print.line`): a staff of one
# line all through it has others on the page, and is drawn as it is there.
MIXED = "lines-mixed"


def _five_for_one(root: ET.Element) -> tuple[dict[str, set[int]], bool]:
    """`five_for_one` on the file as a tree: the bars, and whether the tree
    was changed (which it can be with no bar found, for a bar past the first
    part's last)."""
    changed = False
    parts = root.findall("part")
    drawn = parts[0].findall("measure") if parts else []
    found: dict[str, set[int]] = {}
    above = 0
    for part in parts:
        measures = part.findall("measure")
        staves = max([int(n.text) for n in part.iter("staves") if (n.text or "").isdigit()] or [1])
        for staff in range(1, staves + 1):
            lines, held, clef = 5, [], None
            same: list[tuple[ET.Element, ET.Element]] = []
            for measure in measures:
                for attributes in measure.findall("attributes"):
                    stated = [d for d in attributes.findall("staff-details")
                              if int(d.get("number", 1)) == staff
                              and (d.findtext("staff-lines") or "").strip().isdigit()]
                    for mark in attributes.findall("clef"):
                        if int(mark.get("number", 1)) != staff:
                            continue
                        sign = (mark.findtext("sign") or "").strip()
                        if stated and sign == clef == "percussion":
                            same.append((attributes, mark))
                        clef = sign
                    for details in stated:
                        lines = int(details.findtext("staff-lines"))
                held.append(lines)
            if 1 not in held or (len(set(held)) == 1 and root.get(MIXED) is None):
                continue
            changed = True
            # The clef is said again at such a change, and the page prints it
            # no second time inside a line.
            for attributes, mark in same:
                attributes.remove(mark)
            for at, (measure, count) in enumerate(zip(measures, held)):
                for details in measure.findall("attributes/staff-details"):
                    if int(details.get("number", 1)) == staff:
                        for node in details.findall("staff-lines"):
                            node.text = "5"
                if count != 1 or at >= len(drawn):
                    continue
                for note in measure.findall("note"):
                    if int(note.findtext("staff") or 1) == staff:
                        _on_five(note)
                name = drawn[at].get("id")
                if not name:
                    name = f"{_ONE_LINE_ID}{at}"
                    drawn[at].set("id", name)
                found.setdefault(name, set()).add(above + staff - 1)
        above += staves
    return found, changed


def _line(path: ET.Element) -> list[float] | None:
    met = _STAFF_LINE.match((path.get("d") or "").strip())
    return [float(v) for v in met.groups()] if met else None


def off_the_page(svg: str, bars: dict[str, set[int]]) -> str:
    """The picture with four of the five lines taken off the staves of
    `bars`, and the barlines there as long as a staff of one line has them: a
    space each way.  Each such staff keeps where its five lines were as
    `data-span`, because a bar is as high as it was for a marking or an
    outline laid on it (`viewer.page_boxes`)."""
    if not any(f'id="{name}"' in svg for name in bars):
        return svg
    fast = _off_the_page_as_text(svg, bars)
    return fast if fast is not None else _off_the_page_as_tree(svg, bars)


def _off_the_page_as_tree(svg: str, bars: dict[str, set[int]]) -> str:
    ET.register_namespace("", "http://www.w3.org/2000/svg")
    ET.register_namespace("xlink", "http://www.w3.org/1999/xlink")
    root = ET.fromstring(svg)
    for measure in root.iter(f"{_SVG}g"):
        one = bars.get(measure.get("id") or "")
        if one is None or "measure" not in (measure.get("class") or "").split():
            continue
        ends: list[tuple[float, float]] = []       # (where the line ended, where it ends now)
        staves = [c for c in measure if "staff" in (c.get("class") or "").split()]
        for at in one:
            if at >= len(staves):
                continue
            paths = sorted(((line[1], path) for path in staves[at].findall(f"{_SVG}path")
                            if (line := _line(path)) and line[1] == line[3]), key=lambda p: p[0])
            if len(paths) != 5:
                continue
            ys = [y for y, _ in paths]
            for k, (_, path) in enumerate(paths):
                if k != 2:
                    staves[at].remove(path)
            staves[at].set("data-span", f"{ys[0]:g} {ys[4]:g}")
            ends += [(ys[0], ys[1]), (ys[4], ys[3])]
        for barline in measure.iter(f"{_SVG}g"):
            if "barLine" not in (barline.get("class") or "").split():
                continue
            for path in barline.iter(f"{_SVG}path"):
                line = _line(path)
                if line is None or line[0] != line[2]:
                    continue
                for old, new in ends:
                    for k in (1, 3):
                        if abs(line[k] - old) < 12:      # a barline may run over by half a line's width
                            line[k] = new
                path.set("d", f"M{line[0]:g} {line[1]:g} L{line[2]:g} {line[3]:g}")
    return ET.tostring(root, encoding="unicode")


# `off_the_page` without reading the page into a tree and writing it out
# again, which was 25 ms of every page the editor drew of a part with a staff
# on one line, in Pyodide (2026-12-11).  The text is changed where the tree
# would be, and written as `ET.tostring` writes the tree: Verovio's page and
# ElementTree's writing of it differ only in where the root names its
# namespaces and the line end after the root (measured on the pages of the
# stress part).  Where a page holds anything else ElementTree would write
# otherwise (an entity other than these three, a comment, a declaration, a
# `>` or a line end inside a value, an empty element written open and shut,
# a namespace named again inside), the tree is used as before.
# (each a pattern of its own, which starts with a letter it can look for:
# one pattern of them all took 3.9 ms a page, these 2.6)
_UNSAFE = (re.compile(r"&(?!amp;|lt;|gt;)"), re.compile(r">[^<>]*>"), re.compile(r'="[^"]*[\t\n\r]'))
_TAG = re.compile(r"<(/?)([A-Za-z][\w:.-]*)([^>]*?)(/?)>")
_ROOT_ATTR = re.compile(r'\s([^\s=]+)="([^"]*)"')
_SVG_NS, _XLINK_NS = "http://www.w3.org/2000/svg", "http://www.w3.org/1999/xlink"


def _as_written(svg: str) -> str | None:
    """The page as ElementTree writes it, or None where that cannot be told
    here."""
    head = _TAG.match(svg)
    if (head is None or head.group(2) != "svg" or head.group(1) or head.group(4) or "<!" in svg or "<?" in svg
            or any(unsafe.search(svg) for unsafe in _UNSAFE) or _open_and_shut(svg) or svg.count("xmlns") != 2 or "xlink:" not in svg[head.end():]):
        return None
    attrs = _ROOT_ATTR.findall(head.group(3))
    if dict(attrs).get("xmlns") != _SVG_NS or dict(attrs).get("xmlns:xlink") != _XLINK_NS:
        return None
    rest = "".join(f' {k}="{v}"' for k, v in attrs if k not in ("xmlns", "xmlns:xlink"))
    return f'<svg xmlns="{_SVG_NS}" xmlns:xlink="{_XLINK_NS}"{rest}>' + svg[head.end():].rstrip()


def _open_and_shut(svg: str) -> bool:
    """Whether an element with nothing in it is written with an end tag of
    its own (ElementTree writes it shut in one): a start tag and straight
    after it an end tag.  An end tag after an end tag, or after an element
    shut in one, is not that."""
    at = svg.find("></")
    while at >= 0:
        if svg[at - 1] != "/" and svg[svg.rfind("<", 0, at) + 1] != "/":
            return True
        at = svg.find("></", at + 3)
    return False


def _classes(attrs: str) -> list[str]:
    found = re.search(r'\sclass="([^"]*)"', attrs)
    return found.group(1).split() if found else []


def _off_the_page_as_text(svg: str, bars: dict[str, set[int]]) -> str | None:
    """`off_the_page` on the page as text; None where it cannot be done so."""
    written = _as_written(svg)
    if written is None:
        return None
    svg = written
    edits: list[tuple[int, int, str]] = []
    for opened in re.finditer(r'<g\b[^>]*\sid="([^"]+)"[^>]*>', svg):
        one = bars.get(opened.group(1))
        if one is None:
            continue
        tag = _TAG.match(svg, opened.start())
        if tag is None or tag.group(4) or "measure" not in _classes(tag.group(3)):
            continue
        measure = _element_at(svg, tag)
        if measure is None:
            return None
        ends: list[tuple[float, float]] = []
        staves = [c for c in measure["children"] if "staff" in c["class"]]
        for at in one:
            if at >= len(staves):
                continue
            staff = staves[at]
            paths = sorted(((line[1], c) for c in staff["children"] if c["tag"] == "path"
                            and (line := _line_of(c)) and line[1] == line[3]), key=lambda p: p[0])
            if len(paths) != 5:
                continue
            ys = [y for y, _ in paths]
            for k, (_, path) in enumerate(paths):
                if k != 2:
                    edits.append((path["start"], path["tail"], ""))
            edits.append(_set_attribute(svg, staff, "data-span", f"{ys[0]:g} {ys[4]:g}"))
            ends += [(ys[0], ys[1]), (ys[4], ys[3])]
        for barline in _descendants(measure):
            if barline["tag"] != "g" or "barLine" not in barline["class"]:
                continue
            for path in _descendants(barline):
                line = _line_of(path) if path["tag"] == "path" else None
                if line is None or line[0] != line[2]:
                    continue
                for old, new in ends:
                    for k in (1, 3):
                        if abs(line[k] - old) < 12:
                            line[k] = new
                edits.append(_set_attribute(svg, path, "d", f"M{line[0]:g} {line[1]:g} L{line[2]:g} {line[3]:g}"))
    if len({(a, b) for a, b, _ in edits}) != len(edits):
        return None         # one thing changed twice (a barline in a barline): the tree knows the order
    out, last = [], 0
    for start, stop, text in sorted(edits):
        if start < last:
            return None
        out += [svg[last:start], text]
        last = stop
    return "".join(out) + svg[last:]


def _element_at(svg: str, tag: re.Match) -> dict | None:
    """The element whose tag is `tag`, with everything in it, as dicts:
    tag, start, end (of the element), tail (the end of the text after it),
    attrs (the text of its attributes, and where), class, children."""
    def made(match: re.Match) -> dict:
        return {"tag": match.group(2).split(":")[-1], "start": match.start(), "open": match,
                "class": _classes(match.group(3)), "children": []}
    top = made(tag)
    if tag.group(4):
        top["end"] = tag.end()
    else:
        held = [top]
        for found in _TAG.finditer(svg, tag.end()):
            if found.group(1):
                if found.group(2).split(":")[-1] != held[-1]["tag"]:
                    return None
                held.pop()["end"] = found.end()
                if not held:
                    break
                continue
            child = made(found)
            held[-1]["children"].append(child)
            if found.group(4):
                child["end"] = found.end()
            else:
                held.append(child)
        if held:
            return None
    _tails(svg, top)
    return top


def _tails(svg: str, element: dict) -> None:
    following = svg.find("<", element["end"])
    element["tail"] = following if following >= 0 else len(svg)
    for child in element["children"]:
        _tails(svg, child)


def _descendants(element: dict):
    yield element
    for child in element["children"]:
        yield from _descendants(child)


def _line_of(element: dict) -> list[float] | None:
    found = re.search(r'\sd="([^"]*)"', element["open"].group(3))
    met = _STAFF_LINE.match(found.group(1).strip()) if found else None
    return [float(v) for v in met.groups()] if met else None


def _set_attribute(svg: str, element: dict, name: str, value: str) -> tuple[int, int, str]:
    """The change that sets an attribute as ElementTree does: in its place,
    or after the others."""
    tag = element["open"]
    found = re.search(rf'\s{re.escape(name)}="([^"]*)"', tag.group(3))
    if found:
        return tag.start(3) + found.start(1), tag.start(3) + found.end(1), value
    at = tag.start(3) + len(tag.group(3).rstrip())
    return at, at, f' {name}="{value}"'


# The signs that repeat several bars, by how many: the music font's characters
# for them, dots and all.
# A sign that repeats N bars is a dot, N slashes and a dot (SMuFL repeat1Bar,
# repeat2Bars, repeat4Bars are 1, 2 and 4 of them; the owner, 2026-12-13: "just
# make it create the sign with 2, 3, 4, 5 diagonal lines between the dots").
# Leipzig's slashes stand 242 units apart; the rest is its repeat1Bar outline.
_SLASH = "M{x} 242l-362 -484h-146l362 484h146z"
_DOT = ("M{x} {y}c0 13 4 25 13 34s19 14 32 15c14 0 26 -4 35 -12s14 -19 15 -33c0 -13 -4 -25 -13 -34s-19 -14 "
        "-32 -15c-14 0 -26 4 -35 12s-14 19 -15 33z")


def _repeat_sign(count: int) -> tuple[str, float]:
    """The outline of the sign that repeats `count` bars, and its width, in
    the font's units (as `_glyph`)."""
    slashes = "".join(_SLASH.format(x=508 + 242 * k) for k in range(count))
    return slashes + _DOT.format(x=52, y=118) + _DOT.format(x=361 + 242 * (count - 1), y=-121), 508 + 242 * (count - 1)


def _number(count: int) -> tuple[list[tuple[str, float]], float]:
    """`count` in the font's time-signature digits: each digit's outline and
    how far right it stands, and the width of them all."""
    out, at = [], 0.0
    for digit in str(count):
        outline, width = _glyph(f"E08{digit}")
        out.append((outline, at))
        at += width
    return out, at


def _sounds(measure: ET.Element) -> list[tuple]:
    """What a bar plays, for saying whether two are the same: every note's
    place in its chord, pitch and printed length.  A bar of nothing but rests,
    or of nothing, is empty."""
    out = []
    for note in measure.findall("note"):
        pitch = next((tuple((n.text or "").strip() for n in node)
                      for tag in ("pitch", "unpitched") if (node := note.find(tag)) is not None), None)
        out.append((note.find("chord") is not None, pitch, note.findtext("type"),
                    len(note.findall("dot")), note.findtext("staff") or "1"))
    return out if any(one[1] for one in out) else []


def repeats_apart(musicxml: str, said: frozenset = frozenset()
                  ) -> tuple[str, list[tuple[int, list[str], range]]]:
    """The file with the bars under each sign that repeats two or four bars
    left empty, and what is to be drawn over them: (how many bars, the ids of
    the bars, the staves of the system from 0).

    The page prints such bars empty with the one sign in their middle, whether
    the file has their notes or not, so notes that are the repeated bars' own
    are not drawn.  Where one of the bars has other notes (somebody wrote them
    there) nothing is hidden: that sign, like one of `said` and one of a
    number the font has no sign for, is left for `said_repeats`."""
    if "<measure-repeat" not in musicxml:
        return musicxml, []
    root = ET.fromstring(musicxml)
    signs = _repeats_apart(root, said)
    return (ET.tostring(root, encoding="unicode"), signs) if signs else (musicxml, [])


def _repeats_apart(root: ET.Element, said: frozenset) -> list[tuple[int, list[str], range]]:
    """`repeats_apart` on the file as a tree, which is changed only where a
    sign is found."""
    parts = root.findall("part")
    drawn = parts[0].findall("measure") if parts else []
    signs, above = [], 0
    for part in parts:
        measures = part.findall("measure")
        # What each bar sounds before any sign's bars are emptied: a sign can
        # repeat bars that are themselves under a sign (the owner's second
        # four-bar sign in a row, 2026-12-13, was said in words).
        sounds = [_sounds(measure) for measure in measures]
        # and what each plays: a bar under a sign is held empty, so a sign
        # written out over such bars is held against the bars they play (the
        # owner's sign over bars 304-307, 2026-12-13, was said in words).
        played = sounding.copied(measures)
        plays = [sounds[played.get(b, b)] for b in range(len(measures))]
        staves = max([int(n.text) for n in part.iter("staves") if (n.text or "").isdigit()] or [1])
        found = [(at, attributes, style, style.find("measure-repeat"))
                 for at, measure in enumerate(measures)
                 for attributes in measure.findall("attributes")
                 for style in attributes.findall("measure-style")
                 if style.find("measure-repeat") is not None]
        for k, (at, attributes, style, sign) in enumerate(found):
            text = (sign.text or "").strip()
            count = int(text) if text.isdigit() else 0
            stop = found[k + 1] if k + 1 < len(found) else None
            end = stop[0] if stop else len(measures)
            runs = range(at, end, count) if count > 1 else ()
            if (sign.get("type") != "start" or style.get("number") or not runs
                    or (end - at) % count or at < count or end > len(drawn)
                    or (above, at) in said or (stop and stop[3].get("type") != "stop")
                    or any(sounds[b] not in ([], plays[at - count + (b - at) % count])
                           for b in range(at, end))):
                continue
            for one in (found[k], *([stop] if stop else [])):
                one[2].remove(one[3])
                if not len(one[2]):
                    one[1].remove(one[2])
            for measure in measures[at:end]:
                for node in [n for n in measure if n.tag in ("note", "backup")]:
                    measure.remove(node)
            for first in runs:
                names = []
                for bar in range(first, first + count):
                    if not drawn[bar].get("id"):
                        drawn[bar].set("id", f"repeated-{bar}")
                    names.append(drawn[bar].get("id"))
                signs.append((count, names, range(above, above + staves), (above, at)))
        above += staves
    return signs


def _glyph(code: str) -> tuple[str, float]:
    """A character of the engraver's music font: its outline and its width, in
    the font's units, 250 to a space of the staff."""
    import os

    import verovio

    data = Path(os.path.dirname(verovio.__file__)) / "data"
    path = ET.parse(data / "Leipzig" / f"{code}.xml").getroot().find(".//{*}path")
    width = next(float(g.get("w")) + 2 * float(g.get("x")) for g in
                 ET.parse(data / "Leipzig.xml").getroot().iter("g") if g.get("c") == code)
    return path.get("d"), width


_STROKES = {1: "E220", 2: "E221", 3: "E222"}       # a roll's strokes on a stem
_CUE = 0.75                                         # Verovio draws a cue at 0.54 where a note is 0.72
_PLACED = re.compile(r"translate\(([-\d.]+)[ ,]+([-\d.]+)\)\s*scale\(([-\d.]+)")


def signs_heard(root: ET.Element) -> bool:
    """A sharp, flat or natural drawn on every note that needs one to be
    read as what it sounds; whether any was.  Verovio draws only the
    `<accidental>` a note has, so a note the reading made E sharp with no
    sign of its own looked like the page's E in every drawing and sounded
    wrong: the owner checked a real part's bar against the page, found it
    right, and the doubts' small drawings, which did print the sign, looked
    wrong instead.  Three notes of 601 bars; the drawing has to show them."""
    changed = False
    for part in root.iter("part"):
        for measure, frame in zip(part.findall("measure"), edits.frames(part)):
            notes = [n for n in measure.iter("note") if n.find("pitch") is not None]
            if not notes or (not any(frame.keys.values()) and all(
                    n.find("pitch/alter") is None and n.find("accidental") is None for n in notes)):
                continue
            had = sum(n.find("accidental") is not None for n in notes)
            streams.accidentals(measure, frame)
            changed = changed or sum(n.find("accidental") is not None for n in notes) != had
    return changed


def cue_rolls(musicxml: str) -> tuple[str, dict[str, int]]:
    """Each cue note with a roll on its stem, by an id it is drawn with, and
    how many strokes it has.  Verovio 6.4.1 leaves the strokes off any note
    it draws small, `<cue/>` or `<type size="cue">`: a real part's rolled cue
    in a bar of another player's music came out as plain notes."""
    if not _cue_rolls_wanted(musicxml):
        return musicxml, {}
    root = ET.fromstring(musicxml)
    found = _cue_rolls(root)
    return (ET.tostring(root, encoding="unicode"), found) if found else (musicxml, {})


def _cue_rolls_wanted(musicxml: str) -> bool:
    return "<cue" in musicxml and "tremolo" in musicxml


def _cue_rolls(root: ET.Element) -> dict[str, int]:
    """`cue_rolls` on the file as a tree, which is changed only where a
    note is found."""
    found: dict[str, int] = {}
    for number, note in enumerate(root.iter("note")):
        roll = note.find("notations/ornaments/tremolo")
        if note.find("cue") is None or roll is None or roll.get("type", "single") != "single":
            continue
        try:
            strokes = min(3, max(1, int((roll.text or "3").strip())))
        except ValueError:
            continue
        note.set("id", note.get("id") or f"cue-roll-{number}")
        found[note.get("id")] = strokes
    return found


def with_cue_rolls(svg: str, rolls: dict[str, int]) -> str:
    """The strokes of each rolled cue note drawn on its stem, at the size of
    the cue, where Verovio would put them on a full-size note: about one and a
    half spaces from the stem's end."""
    mine = [name for name in rolls if f'id="{name}"' in svg]
    if not mine:
        return svg
    ET.register_namespace("", "http://www.w3.org/2000/svg")
    ET.register_namespace("xlink", "http://www.w3.org/1999/xlink")
    root = ET.fromstring(svg)
    notes = {g.get("id"): g for g in root.iter(f"{_SVG}g") if g.get("id") in rolls}
    changed = False
    for name in mine:
        note = notes.get(name)
        if note is None:
            continue
        stem = next((g for g in note.iter(f"{_SVG}g") if "stem" in (g.get("class") or "").split()), None)
        path = stem.find(f"{_SVG}path") if stem is not None else None
        line = _line(path) if path is not None else None
        head = next(note.iter(f"{_SVG}use"), None)
        place = _PLACED.search(head.get("transform", "")) if head is not None else None
        if line is None or place is None or line[0] != line[2]:
            continue
        space = 180 * float(place.group(3)) / 0.54          # the cue's head is drawn at 0.54 of a space of 180
        scale = _CUE * space / 250
        tip = max(line[1], line[3], key=lambda y: abs(y - float(place.group(2))))
        down = 1 if tip > float(place.group(2)) else -1
        flagged = any("#E24" in (u.get("{http://www.w3.org/1999/xlink}href") or u.get("href") or "")
                      for u in note.iter(f"{_SVG}use"))     # clear of an eighth's flag
        y = tip - down * (2.4 if flagged else 1.55) * space * _CUE
        outline, _ = _glyph(_STROKES[rolls[name]])
        ET.SubElement(note, f"{_SVG}path", {
            "d": outline, "style": "stroke:none", "class": "stemMod",
            "transform": f"translate({line[0]:g} {y:g}) scale({scale:g} {-scale:g})"})
        changed = True
    return ET.tostring(root, encoding="unicode") if changed else svg


# Noteheads Verovio 6.4.1 reads from MusicXML and draws as another shape,
# measured on every head the editor offers: `triangle` as an ordinary head,
# `inverted triangle` as a slash, `square` as an ordinary head.  None of its
# fonts has a triangle head at all; Leipzig has the square (black, white).
# `circled` (an ordinary head in a ring: a stroke on the rim) is drawn as an
# ordinary head with no ring.
_ODD_HEAD = re.compile(r"<notehead\b[^>]*>\s*(?:triangle|inverted triangle|square|circled)\s*<")
_SQUARE = {True: "E0B9", False: "E0B8"}
# The ordinary heads Verovio draws in their place: filled or not, and their
# width in Leipzig's units (`_glyph`; the device has no font files).
_ORDINARY = {"E0A4": (True, 314.0), "E0A3": (False, 314.0), "E0A2": (False, 405.0)}
_TRIANGLE_HALF_HEIGHT = 133.0       # as high as the ordinary head, Leipzig's E0A4
_TRIANGLE_LINE = 36.0               # the stroke of a hollow one, about a half note's
# The ring, measured on two printed drum parts (2027-01-01): a true circle
# 1.56 spaces wide round a head in its middle, its line about as thin as a
# stem, and the stem tangent on its outside, not going in to the head.
_HEAD_RING = (195.0, 177.0)              # out to its outside and its inside, 250 to a space
_HEAD_RING_WHOLE = (238.0, 220.0)        # round a whole note, which is wider (none was printed)


def odd_heads(musicxml: str) -> tuple[str, dict[str, str]]:
    """The file with each head Verovio would draw as another shape written
    ordinary, and those notes by an id they are drawn with, with the shape
    the file has (`with_odd_heads` draws it).  The owner, choosing them in
    the editor: "upwards triangle does nothing, and downwards sets slash
    notehead instead"; the file had the right head both times."""
    if not _ODD_HEAD.search(musicxml):
        return musicxml, {}
    root = ET.fromstring(musicxml)
    found = _odd_heads(root)
    return (ET.tostring(root, encoding="unicode"), found) if found else (musicxml, {})


def _odd_heads(root: ET.Element) -> dict[str, str]:
    """`odd_heads` on the file as a tree, which is changed only where a
    head is found."""
    found: dict[str, str] = {}
    for number, note in enumerate(root.iter("note")):
        head = note.find("notehead")
        shape = (head.text or "").strip() if head is not None else ""
        if shape not in ("triangle", "inverted triangle", "square", "circled"):
            continue
        head.text = "normal"            # its parentheses and filling stay
        note.set("id", note.get("id") or f"odd-head-{number}")
        found[note.get("id")] = shape
    return found


def _triangle(width: float, up: bool, filled: bool) -> str:
    """A triangle head's outline in the font's units (y upwards), on the
    ordinary head's box; a hollow one has its inside cut out."""
    h = _TRIANGLE_HALF_HEIGHT
    tip = h if up else -h
    corners = [(0.0, -tip), (width, -tip), (width / 2, tip)]

    def outline(points) -> str:
        return "M" + "L".join(f"{round(x, 1):g} {round(y, 1):g}" for x, y in points) + "Z"

    if filled:
        return outline(corners)
    sides = [math.dist(corners[(k + 1) % 3], corners[(k + 2) % 3]) for k in range(3)]
    middle = tuple(sum(s * c[i] for s, c in zip(sides, corners)) / sum(sides) for i in (0, 1))
    area = abs(corners[1][0] - corners[0][0]) * abs(corners[2][1] - corners[0][1]) / 2
    shrink = 1 - _TRIANGLE_LINE / (2 * area / sum(sides))
    inside = [(middle[0] + (x - middle[0]) * shrink, middle[1] + (y - middle[1]) * shrink)
              for x, y in reversed(corners)]
    return outline(corners) + outline(inside)


def _head_ring(outer: float, inner: float) -> str:
    """A ring round the font's zero point: two circles, the inside cut out."""
    def circle(r: float) -> str:
        r, k = round(r, 1), round(r * 0.5523, 1)
        return (f"M{r:g} 0C{r:g} {k:g} {k:g} {r:g} 0 {r:g}C{-k:g} {r:g} {-r:g} {k:g} {-r:g} 0"
                f"C{-r:g} {-k:g} {-k:g} {-r:g} 0 {-r:g}C{k:g} {-r:g} {r:g} {-k:g} {r:g} 0Z")

    return circle(outer) + circle(inner)


def _put_rings(holder: ET.Element, ringed: list[tuple[ET.Element, ET.Element]]) -> None:
    """A ring round the heads `ringed` of a note or a chord.  The stem stays
    where its beam and flag are and each head moves in, so that its ring
    stands against the stem; the dots and the signs beside the heads make
    room for the ring."""
    stem = next((g for g in holder.iter(f"{_SVG}g") if g.get("class") == "stem"), None)
    path = stem.find(f"{_SVG}path") if stem is not None else None
    line = _line(path) if path is not None else None
    left = right = 0.0
    for group, drawn in ringed:
        width = _ORDINARY[(drawn.get("{http://www.w3.org/1999/xlink}href") or drawn.get("href"))[1:5]][1]
        x, y, scale = (float(v) for v in _PLACED.search(drawn.get("transform")).groups())
        outer, inner = _HEAD_RING_WHOLE if width > 314 else _HEAD_RING
        over = outer - width / 2
        # (with no stem, or one of no length, the ring grows to both sides)
        side = 0 if line is None or line[1] == line[3] else -1 if x + width / 2 * scale < line[0] else 1
        left, right = max(left, (over - side * over) * scale), max(right, (over + side * over) * scale)
        x += side * over * scale
        drawn.set("transform", f"translate({x:g}, {y:g}) scale({scale:g}, {scale:g})")
        group.append(ET.Element(f"{_SVG}path", {
            "class": "ring", "d": _head_ring(outer, inner), "style": "fill-rule:evenodd",
            "transform": f"translate({x + width / 2 * scale:g} {y:g}) scale({scale:g} {-scale:g})"}))
    for group in holder.iter(f"{_SVG}g"):
        if group.get("class") == "dots":
            for dot in group:
                if dot.get("cx"):
                    dot.set("cx", f"{float(dot.get('cx')) + right:g}")
        elif group.get("class") == "accid":
            for sign in group:
                sign.set("transform", re.sub(r"translate\((-?[\d.]+)", lambda m: f"translate({float(m[1]) - left:g}",
                                             sign.get("transform", ""), count=1))


def with_odd_heads(svg: str, heads: dict[str, str]) -> str:
    """Each head `odd_heads` wrote ordinary drawn as the shape the file has,
    over the ordinary head Verovio drew and as wide.  A triangle's stem
    starts on its flat side, where the head is widest: Verovio puts it
    beside the middle of an ordinary head, which on a triangle is in the
    air."""
    mine = [name for name in heads if f'id="{name}"' in svg]
    if not mine:
        return svg
    ET.register_namespace("", "http://www.w3.org/2000/svg")
    ET.register_namespace("xlink", "http://www.w3.org/1999/xlink")
    root = ET.fromstring(svg)
    notes = {g.get("id"): g for g in root.iter(f"{_SVG}g") if g.get("id") in heads}
    chords = {id(note): g for g in root.iter(f"{_SVG}g") if g.get("class") == "chord" for note in g}
    rings: dict[int, tuple[ET.Element, list]] = {}
    changed = False
    for name in mine:
        note = notes.get(name)
        group = next((g for g in note if g.get("class") == "notehead"), None) if note is not None else None
        if group is None:
            continue
        drawn = next((u for u in group.findall(f"{_SVG}use") if (u.get("{http://www.w3.org/1999/xlink}href")
                      or u.get("href") or "")[1:5] in _ORDINARY), None)
        place = _PLACED.search(drawn.get("transform", "")) if drawn is not None else None
        if place is None:
            continue
        filled, width = _ORDINARY[(drawn.get("{http://www.w3.org/1999/xlink}href") or drawn.get("href"))[1:5]]
        x, y, scale = (float(v) for v in place.groups())
        shape = heads[name]
        if shape == "circled":
            holder = chords.get(id(note), note)
            rings.setdefault(id(holder), (holder, []))[1].append((group, drawn))
            continue
        if shape == "square":
            outline, wide = _glyph(_SQUARE[filled])
            x += (width - wide) / 2 * scale
            attrs = {"d": outline}
        else:
            attrs = {"d": _triangle(width, shape == "triangle", filled)}
            if not filled:
                attrs["style"] = "fill-rule:evenodd"
            stem = next((g for g in note if g.get("class") == "stem"), None)
            path = stem.find(f"{_SVG}path") if stem is not None else None
            line = _line(path) if path is not None else None
            if line is not None and line[0] == line[2]:
                flat = y + scale * _TRIANGLE_HALF_HEIGHT * (1 if shape == "triangle" else -1)
                near = 1 if abs(line[1] - y) <= abs(line[3] - y) else 3
                line[near] = flat
                path.set("d", f"M{line[0]:g} {line[1]:g} L{line[2]:g} {line[3]:g}")
        attrs["transform"] = f"translate({x:g} {y:g}) scale({scale:g} {-scale:g})"
        at = list(group).index(drawn)
        group.remove(drawn)
        group.insert(at, ET.Element(f"{_SVG}path", attrs))
        changed = True
    for holder, ringed in rings.values():
        _put_rings(holder, ringed)
        changed = True
    return ET.tostring(root, encoding="unicode") if changed else svg


def _repeat_paths(count: int, rows: list[list[float]]) -> list[dict[str, str]]:
    """The sign that repeats `count` bars and its number, as the attributes
    of the paths that draw them on the staff whose lines in the bar before
    the sign's middle are `rows`."""
    ys = sorted(row[1] for row in rows)
    space = (ys[-1] - ys[0]) / (len(ys) - 1) if len(ys) > 1 else 180.0
    middle = (ys[0] + ys[-1]) / 2
    scale = space / 250
    x = max(row[2] for row in rows) if count % 2 == 0 else (
        min(min(row[0], row[2]) for row in rows) + max(max(row[0], row[2]) for row in rows)) / 2
    sign, wide = _repeat_sign(count)
    digits, figure = _number(count)
    return [{"d": outline, "style": "stroke:none",
             "transform": f"translate({x + (dx - width / 2) * scale:g} {y:g}) scale({scale:g} {-scale:g})"}
            for outline, dx, width, y in ((sign, 0.0, wide, middle),
                                          *((o, d, figure, middle - 3.4 * space) for o, d in digits))]


_SYSTEM_OPENS = re.compile(r'<g\b[^>]*\sclass="(?:[^"]*\s)?system(?:\s[^"]*)?"[^>]*>')


def _repeat_signs_as_text(svg: str, mine: list) -> tuple[str, set, set] | None:
    """`with_repeat_signs` on one page as text, as `_off_the_page_as_text`:
    the page, the signs drawn and the signs cut by the end of a line; None
    where it cannot be done so."""
    svg = _as_written(svg)
    if svg is None:
        return None
    systems = [m.start() for m in _SYSTEM_OPENS.finditer(svg)]
    if not systems:
        return None
    placed, cut, edits = set(), set(), []
    for count, names, staves, key in mine:
        on, tags = set(), []
        for name in names:
            # (a bar is on a page once; an id written twice is the tree's)
            if svg.count(f' id="{name}"') > 1:
                return None
            at = svg.find(f' id="{name}"')
            tag = _TAG.match(svg, svg.rfind("<", 0, at)) if at >= 0 else None
            real = tag is not None and "measure" in _classes(tag.group(3))
            on.add(bisect.bisect_right(systems, tag.start()) if real else 0)
            tags.append(tag)
        if len(on) != 1 or 0 in on:
            cut.add(key)
            continue
        placed.add(key)
        measure = _element_at(svg, tags[(count - 1) // 2])
        if measure is None:
            return None
        before = [c for c in measure["children"] if "staff" in c["class"]]
        for at in staves:
            if at >= len(before):
                continue
            rows = [row for c in before[at]["children"] if c["tag"] == "path"
                    and (row := _line_of(c)) and row[1] == row[3]]
            if not rows:
                continue
            drawn = "".join("<path " + " ".join(f'{k}="{v}"' for k, v in path.items()) + " />"
                            for path in _repeat_paths(count, rows))
            shut = svg.rfind("</", 0, before[at]["end"])
            edits.append((shut, f'<g class="multiRpt">{drawn}</g>'))
    out, last = [], 0
    for at, text in sorted(edits, key=lambda e: e[0]):
        out += [svg[last:at], text]
        last = at
    return "".join(out) + svg[last:], placed, cut


def with_repeat_signs(pages: list[str], signs: list) -> tuple[list[str], frozenset]:
    """The pages with each sign in the middle of its bars and its number over
    it, as they are printed, and the signs that could not be: their bars are
    not on one line."""
    ET.register_namespace("", "http://www.w3.org/2000/svg")
    ET.register_namespace("xlink", "http://www.w3.org/1999/xlink")
    out, undone = list(pages), {key for *_, key in signs}
    wrong = set()
    for number, svg in enumerate(pages):
        mine = [sign for sign in signs if any(f'id="{name}"' in svg for name in sign[1])]
        if not mine:
            continue
        written = _repeat_signs_as_text(svg, mine)
        if written is not None:
            out[number], placed, cut = written
            undone -= placed
            wrong |= cut
            continue
        root = ET.fromstring(svg)
        lines = [{m.get("id"): m for m in system.iter(f"{_SVG}g")
                  if "measure" in (m.get("class") or "").split()}
                 for system in root.iter(f"{_SVG}g") if "system" in (system.get("class") or "").split()]
        for count, names, staves, key in mine:
            line = next((held for held in lines if all(name in held for name in names)), None)
            if line is None:
                wrong.add(key)
                continue
            undone.discard(key)
            # Between the two bars in the middle, which is where the first of
            # them ends; in the middle of the middle bar of an odd number.
            before = [c for c in line[names[(count - 1) // 2]] if "staff" in (c.get("class") or "").split()]
            for at in staves:
                if at >= len(before):
                    continue
                rows = [row for p in before[at].findall(f"{_SVG}path")
                        if (row := _line(p)) and row[1] == row[3]]
                if not rows:
                    continue
                group = ET.SubElement(before[at], f"{_SVG}g", {"class": "multiRpt"})
                for path in _repeat_paths(count, rows):
                    ET.SubElement(group, f"{_SVG}path", path)
        out[number] = ET.tostring(root, encoding="unicode")
    return out, frozenset(wrong | undone)


# A hairpin that starts at a dynamic.
#
# Verovio 6.4.1 links a hairpin to a dynamic on the same note of the same
# staff and starts it half a unit (a quarter of a space) after the dynamic's
# right edge -- unless what is left before the hairpin's end is under two
# units (one space).  Then it draws the hairpin from the note, through the
# dynamic (`View::DrawHairpin`, "adjustedX2 - adjustedX1 >= unit * 2"); its
# spacing makes no room for the dynamic.  A crescendo over one quarter ran
# 2.8 spaces into the "mf" at its start (71 of 147 made-up bars overlapped,
# 2026-12-07; no option or form of the file changes it).  So each such
# hairpin is begun where Verovio would have begun it.
#
# Cheaply, because the device draws every page again after each written
# note: only the hairpins and dynamics are read, by pattern, and a page with
# no hairpin is handed back as it came.  A dynamic's width is its glyphs' own
# in the music font (Leipzig, which every drawing here uses), and a glyph's
# scale says the staff's space (a quarter of the font's size).  The first
# version asked Verovio for every symbol's box and read the whole page into a
# tree: about 30 ms a page with hairpins on the PC.

# Leipzig's dynamics (E520-E53D): x, y, w, h in its units (1000 to the em).
_DYNAMIC_GLYPHS = {
    "E520": (-49, -167, 382, 430), "E521": (-44, -18, 472, 280), "E522": (-143, -223, 448, 665),
    "E523": (-20, 0, 245, 259), "E524": (0, 0, 194, 270), "E525": (-36, -16, 296, 265),
    "E526": (-39, -18, 352, 280), "E527": (-49, -167, 1882, 430), "E528": (-49, -167, 1582, 430),
    "E529": (-49, -167, 1282, 430), "E52A": (-49, -167, 982, 430), "E52B": (-49, -167, 682, 430),
    "E52C": (-44, -167, 782, 430), "E52D": (-44, -223, 754, 665), "E52E": (-49, -223, 687, 665),
    "E52F": (-143, -223, 698, 665), "E530": (-144, -223, 908, 667), "E531": (-144, -223, 1140, 667),
    "E532": (-144, -223, 1374, 667), "E533": (-143, -223, 1605, 667), "E534": (-143, -223, 708, 665),
    "E535": (-143, -223, 635, 665), "E536": (0, -223, 499, 665), "E537": (0, -223, 761, 665),
    "E538": (0, -223, 1061, 665), "E539": (0, -223, 688, 665), "E53A": (0, -223, 1021, 665),
    "E53B": (0, -223, 920, 665), "E53C": (-20, -223, 550, 665), "E53D": (-20, -223, 737, 665),
}
_MARKED = re.compile(r'<g id="[^"]*" class="(hairpin|dynam)">(.*?)</g>', re.S)
_USE_AT = re.compile(r'href="#(E5[23][0-9A-F])[^"]*" transform="translate\((-?[\d.]+),\s*(-?[\d.]+)\)\s*scale\((-?[\d.]+)')
_TEXT_AT = re.compile(r'<text x="(-?[\d.]+)" y="(-?[\d.]+)"')
_TSPAN = re.compile(r'<tspan([^>]*)>([^<]*)</tspan>')
_ATTR = re.compile(r'([\w-]+)="([^"]*)"')
_POINTS = re.compile(r'points="([^"]*)"')
_RING = re.compile(r'<ellipse\b[^>]*?\bcx="(-?[\d.]+)"[^>]*?\brx="(-?[\d.]+)"')
_POINT = re.compile(r"(-?[\d.]+),(-?[\d.]+)")
_LINE_ACROSS = re.compile(r'<path d="M(-?[\d.]+) (-?[\d.]+) L(-?[\d.]+) \2"')


def _dynamic_drawn(body: str) -> tuple[list[float], float] | None:
    """Where a dynamic is inked, [left, top, right, bottom], and the space
    of its staff: from its glyphs, or for one in words from its text (a
    letter about half its size wide)."""
    xs, ys, space = [], [], None
    for code, x, y, scale in _USE_AT.findall(body):
        gx, gy, gw, gh = _DYNAMIC_GLYPHS.get(code, (0, -223, 500, 665))
        x, y, s = float(x), float(y), float(scale)
        xs += [x + gx * s, x + (gx + gw) * s]
        ys += [y - (gy + gh) * s, y - gy * s]
        space = s * 250
    if not xs and (at := _TEXT_AT.search(body)):
        x = left = float(at.group(1))
        y, tallest = float(at.group(2)), 0.0
        for attrs, text in _TSPAN.findall(body):
            a = dict(_ATTR.findall(attrs))
            size = float(a.get("font-size", "0px").rstrip("px") or 0)
            if not text.strip() or not size:
                continue
            spacing = float(a.get("letter-spacing", "0px").rstrip("px") or 0)
            if a.get("font-family") == "Leipzig":
                for ch in text:
                    gx, gy, gw, gh = _DYNAMIC_GLYPHS.get(f"{ord(ch):X}", (0, -223, 500, 665))
                    x += (gx + gw) * size / 1000 + spacing
                space = size / 4
            else:
                x += sum((0.25 if ch in " \xa0" else 0.5) * size for ch in text) + spacing * len(text)
            tallest = max(tallest, size)
        if x > left:
            xs, ys = [left, x], [y - 0.8 * tallest, y + 0.25 * tallest]
    if not xs:
        return None
    return [min(xs), min(ys), max(xs), max(ys)], space or 180.0


def _hairpin_drawn(body: str) -> dict | None:
    lines = [[[float(a), float(b)] for a, b in _POINT.findall(p)] for p in _POINTS.findall(body)]
    rings = [[float(cx), float(rx)] for cx, rx in _RING.findall(body)]
    xs = [x for line in lines for x, _ in line] + [v for cx, rx in rings for v in (cx - rx, cx + rx)]
    ys = [y for line in lines for _, y in line]
    if not lines or len(xs) < 2:
        return None
    return {"lines": lines, "rings": rings, "box": [min(xs), min(ys), max(xs), max(ys)], "moved": False}


def _stretch(pin: dict, begin: float, end: float) -> None:
    """The hairpin drawn from `begin` to `end`: each point goes with the end
    it is nearer, so a niente's circle keeps its size and its place."""
    left, right = pin["box"][0], pin["box"][2]

    def moved(x: float) -> float:
        return x + (begin - left if abs(x - left) <= abs(x - right) else end - right)

    for line in pin["lines"]:
        for point in line:
            point[0] = moved(point[0])
    for ring in pin["rings"]:
        ring[0] = moved(ring[0])
    pin["box"][0], pin["box"][2] = begin, end
    pin["moved"] = True


def _meets(a: list[float], b: list[float]) -> bool:
    return a[1] <= b[3] and b[1] <= a[3]


def hairpins_after_dynamics(svg: str) -> str:
    """The page with each hairpin that Verovio drew through the dynamic at
    its start begun a quarter of a space after the dynamic, as Verovio
    begins one with room.  It is a space long at least, Verovio's own
    shortest: where that runs past its end it is lengthened to the right,
    and where that would run into the next dynamic or hairpin (or off the
    staff) the dynamic is moved left instead, by half its width at most.
    Where two dynamics already stand on one another nothing is moved.  Only
    where the two are drawn changes, never the music; a page with nothing to
    move is handed back as it came."""
    if 'class="hairpin"' not in svg or 'class="dynam"' not in svg:
        return svg
    dynams, pins = [], []
    for found in _MARKED.finditer(svg):
        if found.group(1) == "dynam":
            if drawn := _dynamic_drawn(found.group(2)):
                dynams.append({"at": found.start(2), "box": drawn[0], "space": drawn[1], "moved": 0.0})
        elif pin := _hairpin_drawn(found.group(2)):
            pins.append({**pin, "span": found.span(2)})
    if not dynams or not pins:
        return svg
    staff = None

    def staff_end(band: list[float], space: float) -> float:
        nonlocal staff
        if staff is None:
            staff = [(float(x2), float(y)) for _x1, y, x2 in _LINE_ACROSS.findall(svg)]
        near = [x2 for x2, y in staff if abs(y - (band[1] + band[3]) / 2) <= 8 * space]
        return max(near, default=math.inf)

    changed = False
    for pin in sorted(pins, key=lambda one: one["box"][0]):
        changed = _after_its_dynamic(pin, dynams, pins, staff_end) or changed
    if not changed:
        return svg
    edits = []
    for pin in pins:
        if pin["moved"]:
            start, stop = pin["span"]
            lines, rings = iter(pin["lines"]), iter(pin["rings"])
            body = _POINTS.sub(lambda _m: 'points="' + " ".join(f"{x:g},{y:g}" for x, y in next(lines)) + ' "',
                               svg[start:stop])
            body = re.sub(r'(<ellipse\b[^>]*?\bcx=")(-?[\d.]+)', lambda m: f"{m.group(1)}{next(rings)[0]:g}", body)
            edits.append((start, stop, body))
    for one in dynams:
        if one["moved"]:
            # (the dynamic's own group: the transform goes on its opening tag)
            tag = svg.rindex('class="dynam"', 0, one["at"]) + len('class="dynam"')
            edits.append((tag, tag, f' transform="translate({one["moved"]:g} 0)"'))
    out, last = [], 0
    for start, stop, text in sorted(edits):
        out += [svg[last:start], text]
        last = stop
    return "".join(out) + svg[last:]


def _after_its_dynamic(pin: dict, dynams: list[dict], pins: list[dict], staff_end) -> bool:
    band = pin["box"]
    left, right = band[0], band[2]
    start = next((one for one in dynams if _meets(one["box"], band)
                  and one["box"][0] <= left + one["space"] / 2 and one["box"][2] > left), None)
    if start is None:
        return False
    unit = start["space"] / 2
    box = start["box"]
    others = [one for one in dynams if one is not start and _meets(one["box"], band)]
    if any(one["box"][0] < box[2] and box[0] < one["box"][2] for one in others):
        return False            # Verovio set two dynamics on one another: no room to make
    begin = box[2] + unit / 2
    # What it may not run into: the next dynamic or hairpin beside it, and
    # the end of the staff.
    limit = min([staff_end(band, start["space"])]
                + [one["box"][0] - unit / 2 for one in others if one["box"][0] > box[0]]
                + [one["box"][0] - unit / 2 for one in pins
                   if one is not pin and one["box"][0] > left and _meets(one["box"], band)])
    end = min(max(right, begin + 2 * unit), limit)
    short = begin + 2 * unit - end
    if short > 0:
        # No room after it: the dynamic goes left, by half its width at
        # most, and not into a dynamic before it or past where a hairpin
        # that ends at it would be under a space long.
        ending = [one for one in pins if one is not pin and _meets(one["box"], band)
                  and one["box"][0] < box[0] and box[0] - unit <= one["box"][2] <= box[2]]
        floor = max([one["box"][2] + unit / 2 for one in others if one["box"][2] <= box[0]]
                    + [one["box"][0] + 2.5 * unit for one in ending], default=-math.inf)
        short = min(short, (box[2] - box[0]) / 2, max(0.0, box[0] - floor))
        if end - (begin - short) < unit:
            return False
        start["moved"] -= short
        begin -= short
        box[0] -= short
        box[2] -= short
        for one in ending:          # a hairpin that ends at it ends before it still
            if one["box"][2] > box[0] - unit / 2:
                _stretch(one, one["box"][0], box[0] - unit / 2)
    if abs(begin - left) < 0.5 and abs(end - right) < 0.5:
        return False
    _stretch(pin, begin, end)
    return True


# ------------------------------------------------- circled crosses, full size
#
# Leipzig's circled cross (noteheadCircleX, E0B3) is 249 units wide and high,
# a staff space, where its black head (E0A4) is 314 wide: the circle drew at
# 79% of a note's width, and the owner, holding a suspended-cymbal part,
# asked why it was smaller than the other heads on the page (2026-12-10).  A
# printed circled cross is the width of a normal head (Opus on that part;
# Leland's is 325 to its black head's 325, Gootville's 360 to 316, Petaluma's
# 344 to 334; only Bravura's, which Leipzig's copies, fits inside a space).
# Verovio has no option for a head's size, and MusicXML none for this one, so
# each circled cross is drawn larger where Verovio put it: grown to a black
# head's width from the side its stem is on, so the stem still meets it (a
# head left of its stem keeps its right edge, one right of it its left edge,
# one with no stem its middle).  By pattern, like the hairpins: a page with
# no circled cross is handed back as it came.

_HEAD_WIDTH = {"E0A4": 314.0, "E0B3": 249.0}       # Leipzig.xml's w, in its units
_CIRCLED = re.compile(r'(<use (?:xlink:)?href="#E0B3-[^"]*" transform=")translate\((-?[\d.]+),\s*(-?[\d.]+)\)'
                      r'\s*scale\((-?[\d.]+),\s*(-?[\d.]+)\)"')
_G_EDGE = re.compile(r'<g\b|</g>')
_STEM = re.compile(r'class="stem">\s*<path d="M(-?[\d.]+) [-\d.]+ L\1 [-\d.]+"(?: stroke-width="([\d.]+)")?')


def _closes(svg: str, start: int) -> int:
    """Where the group opened at `start` ends."""
    depth = 0
    for edge in _G_EDGE.finditer(svg, start):
        depth += 1 if edge.group() == "<g" else -1
        if depth == 0:
            return edge.end()
    return len(svg)


def _stem_of(svg: str, at: int) -> tuple[float, float] | None:
    """The stem (x, thickness) of the note whose head is drawn at `at`, its
    own or its chord's; None for a note with none."""
    note = svg.rfind('class="note"', 0, at)
    if note < 0:
        return None
    note = svg.rfind("<g", 0, note)
    end = _closes(svg, note)
    found = _STEM.search(svg, note, end)
    if found is None:
        chord = svg.rfind('class="chord"', 0, note)
        chord = svg.rfind("<g", 0, chord) if chord >= 0 else -1
        if chord >= 0 and _closes(svg, chord) > end:
            found = _STEM.search(svg, chord, note)
    return (float(found.group(1)), float(found.group(2) or 0)) if found else None


_LEDGERS = re.compile(r'(<g class="ledgerLines[^"]*">)(.*?)</g>', re.S)
_LEDGER = re.compile(r'<path d="M(-?[\d.]+) (-?[\d.]+) L(-?[\d.]+) \2"')


def circled_heads_full_size(svg: str) -> str:
    """Each circled cross drawn the width of a black head, against its stem,
    and the ledger lines through it or between it and its staff reaching as
    far past the larger head as they reached past the small one."""
    if "#E0B3-" not in svg:
        return svg
    grow = _HEAD_WIDTH["E0A4"] / _HEAD_WIDTH["E0B3"]
    grown: list[tuple[float, float, float, float, float, float]] = []

    def larger(found: re.Match) -> str:
        x, y, sx, sy = (float(found.group(n)) for n in range(2, 6))
        small, large = _HEAD_WIDTH["E0B3"] * sx, _HEAD_WIDTH["E0A4"] * sx
        was = x
        stem = _stem_of(svg, found.start())
        if stem is None:
            x -= (large - small) / 2
        elif x + small / 2 < stem[0]:
            x = stem[0] + stem[1] / 2 - large
        else:
            x = stem[0] - stem[1] / 2
        grown.append((was, was + small, x, x + large, y, 250 * sy))
        return f'{found.group(1)}translate({x:g}, {y:g}) scale({sx * grow:g}, {sy * grow:g})"'

    svg = _CIRCLED.sub(larger, svg)

    def reaching(found: re.Match) -> str:
        left, y, right = float(found.group(1)), float(found.group(2)), float(found.group(3))
        for old_left, old_right, new_left, new_right, at, space in grown:
            if left <= (old_left + old_right) / 2 <= right and abs(y - at) <= 5 * space:
                past = max(0.0, min(old_left - left, right - old_right))
                left, right = min(left, new_left - past), max(right, new_right + past)
        return f'<path d="M{left:g} {found.group(2)} L{right:g} {found.group(2)}"'

    if "ledgerLines" in svg:
        svg = _LEDGERS.sub(lambda g: g.group(1) + _LEDGER.sub(reaching, g.group(2)) + "</g>", svg)
    return svg


# ------------------------------------------------------- let ring, to the bar's end
#
# A note let ring is `<tied type="let-ring"/>`, an arc from the note to
# nothing.  Verovio 6.4.1 reads it as an MEI `<lv>` that ends 1.25 of the
# file's `<divisions>` after the note begins (tstamp2 onset + 1.25/divisions
# beats, measured at divisions 1 and 4): at divisions 840, the owner's
# part, that is where the note itself stands, and the arc came out drawn
# backwards over its own head, a cap a third of a space wide, as if the
# note were tied to itself (2026-12-11).  An engraver draws let ring from
# the right of the head out towards the end of the bar, and the owner asked
# for that: "make it render properly and just go to the end of the bar".
# MusicXML has no way to say where the arc ends, and the file is not
# changed, so each arc is drawn again where Verovio put it, by pattern like
# the hairpins: from the right of its head to half a space before the
# bar's barline, or before the next note of its voice where one comes
# first, as high and as thick as Verovio drew it (its ties are the same
# height from 1 to 9 spaces long).  An arc Verovio already drew forwards
# keeps its start.

_LV = re.compile(r'<g\b[^>]*\bclass="lv"[^>]*>\s*<path d="([^"]+)"')
_NUMBER = re.compile(r"-?\d+(?:\.\d+)?")
_HEAD_AT = re.compile(r'class="notehead">\s*<use (?:xlink:)?href="#(E[0-9A-F]{3})-[^"]*" transform="translate\('
                      r'(-?[\d.]+),\s*(-?[\d.]+)\)\s*scale\((-?[\d.]+)')
_STAFF_AT = re.compile(r'<g\b[^>]*\bclass="staff"[^>]*>')
_LAYER_AT = re.compile(r'<g\b[^>]*\bclass="layer"[^>]*>')
_BARLINE_AT = re.compile(r'<g\b[^>]*\bclass="barLine[^"]*"[^>]*>')
_STAFF_LINE_AT = re.compile(r'\s*<path d="M(-?[\d.]+) (-?[\d.]+) L(-?[\d.]+) \2"[^>]*/>')
_X_OF = re.compile(r'(?:\bM|translate\()(-?[\d.]+)')
_HEAD_WIDTHS = {"E0A2": 405.0, "E0A3": 314.0, "E0A4": 314.0, "E0A9": 290.0, "E0B3": 249.0,
                "E0FA": 405.0, "E0FB": 314.0, "E0A0": 545.0, "E0A1": 348.0}   # Leipzig.xml's w


def let_ring_to_bar_end(svg: str) -> str:
    """The page with each let-ring arc drawn from the right of its head to
    the end of its bar (or the next note of its voice); a page with none is
    handed back as it came."""
    if 'class="lv"' not in svg:
        return svg
    edits = []
    for found in _LV.finditer(svg):
        drawn = _rung(svg, found)
        if drawn is not None:
            edits.append((found.start(1), found.end(1), drawn))
    if not edits:
        return svg
    out, last = [], 0
    for start, stop, text in edits:
        out += [svg[last:start], text]
        last = stop
    return "".join(out) + svg[last:]


def _staves_of(svg: str, measure: int, before: int) -> list[tuple[int, int, float, float, float, float]]:
    """Each staff of the measure opened at `measure` that comes before
    `before`: (where it starts, ends, its top and bottom line, its right end,
    a staff space)."""
    staves = []
    for staff in _STAFF_AT.finditer(svg, measure, before):
        lines, at = [], staff.end()
        while (line := _STAFF_LINE_AT.match(svg, at)) is not None:
            lines.append((float(line.group(2)), float(line.group(3))))
            at = line.end()
        if len(lines) >= 2:
            top, bottom = min(y for y, _ in lines), max(y for y, _ in lines)
            staves.append((staff.start(), _closes(svg, staff.start()), top, bottom,
                           max(x for _, x in lines), (bottom - top) / (len(lines) - 1)))
    return staves


def _rung(svg: str, found: re.Match) -> str | None:
    """The path of one let-ring arc as it should be drawn, or None to leave
    it as Verovio drew it."""
    numbers = [float(v) for v in _NUMBER.findall(found.group(1))]
    if len(numbers) != 14:
        return None
    x1, y1, _a1, b1, _a2, _b2, x2, _y2, _c1, d1 = numbers[:10]
    measure = svg.rfind('class="measure"', 0, found.start())
    if measure < 0:
        return None
    measure = svg.rfind("<g", 0, measure)
    staves = _staves_of(svg, measure, found.start())
    if not staves:
        return None
    start, end, top, bottom, right, space = min(
        staves, key=lambda s: 0.0 if s[2] <= y1 <= s[3] else min(abs(y1 - s[2]), abs(y1 - s[3])))
    left = min(x1, x2)
    heads = [(float(h.group(2)), float(h.group(3)), _HEAD_WIDTHS.get(h.group(1), 314.0) * float(h.group(4)), h.start())
             for h in _HEAD_AT.finditer(svg, start, end)]
    beside = [h for h in heads if h[0] <= left + space / 2 and h[0] + h[2] >= left - 0.6 * space
              and abs(h[1] - y1) <= 1.5 * space]
    if not beside:
        return None
    head_x, head_y, width, at = min(beside, key=lambda h: (abs(h[1] - y1), -h[0]))
    # The next note of its voice: in its layer, after its note (or chord).
    layer = max((one.start() for one in _LAYER_AT.finditer(svg, start, at)), default=-1)
    if layer < 0:
        return None
    note = svg.rfind("<g", 0, svg.rfind('class="note"', 0, at))
    after = _closes(svg, note)
    chord = svg.rfind('class="chord"', layer, note)
    if chord >= 0:
        chord = svg.rfind("<g", 0, chord)
        if _closes(svg, chord) > after:
            after = _closes(svg, chord)
    layer_end = _closes(svg, layer)
    later = [h[0] for h in heads if after <= h[3] < layer_end and h[0] > head_x]
    barline = _BARLINE_AT.search(svg, found.end(), _closes(svg, measure))
    xs = [float(x) for x in _X_OF.findall(svg, barline.end(), _closes(svg, barline.start()))] if barline else []
    outward = 1.0 if (b1 - y1) + (d1 - y1) > 0 else -1.0
    if x2 > x1 and x1 >= head_x + width - 0.1 * space:
        begin, y = x1, y1                       # Verovio's own start, already right of the head
    else:
        begin, y = head_x + width + 0.3 * space, head_y + outward * space / 4
    if later:
        # Short of the next note by a space, and two and a half long at
        # most: an arc that reaches the next head reads as a tie to it.
        stop = min(min(later) - space, begin + 2.5 * space)
        if stop - begin < space:
            stop = min(later) - 0.3 * space
    else:
        stop = (min(xs) if xs else right) - space / 2
    if stop - begin < 0.6 * space:
        return None
    reach, o1, o2 = stop - begin, b1 - y1, d1 - y1
    near, far = begin + 0.27 * reach, stop - 0.27 * reach

    def point(x: float, y_: float) -> str:
        return f"{round(x)},{round(y_)}"
    return (f"M{point(begin, y)} C{point(near, y + o1)} {point(far, y + o1)} {point(stop, y)} "
            f"C{point(far, y + o2)} {point(near, y + o2)} {point(begin, y)}")


def draw_pages(musicxml: str, page_width_px: int = 2100,
               page_height_px: int = 2970, options: dict | None = None,
               most: int | None = None, again: list[tuple] | None = None) -> list[str]:
    """MusicXML text as SVG pages.  An `id` on a measure or a note in the
    file is kept on what is drawn, which is how the editor knows which note
    was touched.  `most`: only that many pages are drawn, for a file that is
    cut to be one page of a score (`one_page`); of the page after them there
    is the first bar's id and nothing else.  `again`: the same file
    laid out once more when that is done, without its being read again, for
    each (options, bar): what page the bar is then on, or for None the first
    page as the engraver draws it.  Those come last, as text; "" from an
    engraver that cannot."""
    return _elsewhere(_draw_pages, musicxml, page_width_px, page_height_px, options, most, again)


def _draw_pages(musicxml: str, page_width_px: int, page_height_px: int,
                options: dict | None, most: int | None = None, again: list[tuple] | None = None) -> list[str]:
    made = toolkit(page_width_px, page_height_px)
    if options:
        made.setOptions(options)
    pages, missed = _drawn(made, musicxml, frozenset(), most)
    if not missed:
        return pages + _laid_again(made, again) if again else pages
    # A sign whose bars came on two lines is said in words instead, from the
    # options given (a chosen line may have set the breaks to "line").
    made.setOptions(_options(page_width_px, page_height_px))
    if options:
        made.setOptions(options)
    pages = _drawn(made, musicxml, missed, most)[0]
    return pages + _laid_again(made, again) if again else pages


def _laid_again(made, times: list[tuple]) -> list[str]:
    try:
        redo = made.redoLayout
    except AttributeError:          # the app's worker, older than this code, hands over none
        return ["" for _ in times]
    out, was = [], None
    for options, bar in times:
        if options != was:
            made.setOptions(options)
            redo('{"resetCache": false}')
            was = options
        out.append(made.renderToSVG(1) if bar is None else str(made.getPageWithElement(bar)))
    return out


def with_rests_on_every_staff(svg: str) -> str:
    """A multi-bar rest of an instrument with several staves, on all of them:
    Verovio writes it on the first and leaves the others blank."""
    if 'class="multiRest' not in svg:
        return svg
    ET.register_namespace("", "http://www.w3.org/2000/svg")
    ET.register_namespace("xlink", "http://www.w3.org/1999/xlink")
    root = ET.fromstring(svg)

    def kind(node: ET.Element) -> str:
        return (node.get("class") or "").split(" ")[0]

    def top(staff: ET.Element) -> float | None:
        line = next((c for c in staff if c.tag.endswith("path")), None)
        found = re.match(r"M\s*[-\d.]+[ ,]+([-\d.]+)", line.get("d", "")) if line is not None else None
        return float(found.group(1)) if found else None

    changed = False
    for measure in [g for g in root.iter() if kind(g) == "measure"]:
        above = None
        for staff in [g for g in measure if kind(g) == "staff"]:
            sign = next((g for g in staff.iter() if kind(g) == "multiRest"), None)
            at = top(staff)
            if sign is not None:
                above = (sign, at)
                continue
            into = next((g for g in staff if kind(g) == "layer"), None)
            if above is None or into is None or at is None or above[1] is None or any(
                    kind(g) in ("note", "rest", "mRest", "chord") for g in into.iter()):
                continue
            again = copy.deepcopy(above[0])
            for node in again.iter():
                node.attrib.pop("id", None)
            moved = ET.SubElement(into, "{http://www.w3.org/2000/svg}g", transform=f"translate(0 {at - above[1]:g})")
            moved.append(again)
            changed = True
    return ET.tostring(root, encoding="unicode") if changed else svg


_BAR_ID = re.compile(r'<measure\b[^>]*?\bid="(m-\d+-\d+)"')
_MEASURE_ID = re.compile(r'id="m-\d+-\d+"')


def _prepared_apart(musicxml: str, said: frozenset) -> tuple[str, list, dict, dict, dict]:
    """The file as Verovio is handed it, a pass at a time, each reading the
    file the one before wrote: what `_prepared` does where it cannot be sure
    of doing the same in one go."""
    music, signs = repeats_apart(musicxml, said)
    music, one_line = five_for_one(for_verovio(music))
    music, rolls = cue_rolls(music)
    music, odd = odd_heads(music)
    return music, signs, one_line, rolls, odd


def _prepared(musicxml: str, said: frozenset) -> tuple[str, list, dict, dict, dict]:
    """The file as Verovio is handed it, and what each pass found: the signs
    for several bars, the bars on one line, the rolled cues and the odd heads.

    The passes read and wrote the file one after another: for every page the
    editor drew, the file was read three times and written out two or three
    (in Pyodide 50 to 100 ms of `for_verovio` and 30 to 100 of `five_for_one`
    on a page of the stress part, 2026-12-11).  Here it is read once, every
    pass changes the one tree, and it is written once.  Each pass's question
    of the file (does it hold a multi-bar rest, a staff of other lines, ...)
    is asked of the file as it came, which is the same answer as of the file
    the pass before wrote: none of them puts in or takes out what a later one
    looks for.  A sign for several bars can, by taking its bars' notes away,
    so there the questions are asked again, of the tree (`_wanted_of`).  A
    staff changed with no bar found to draw on one line is done the old way
    (`_prepared_apart`)."""
    signed = _signed(musicxml)
    staves = _staves_wanted(musicxml)
    wanted = ("<measure-repeat" in musicxml, staves or _for_verovio_wanted(musicxml, signed),
              "<staff-lines>" in musicxml, _cue_rolls_wanted(musicxml),
              _ODD_HEAD.search(musicxml) is not None)
    if not any(wanted):
        return musicxml, [], {}, {}, {}
    root = ET.fromstring(musicxml)
    signs = _repeats_apart(root, said) if wanted[0] else []
    if signs:
        signed, wanted = _wanted_of(root)
    changed = (staves or wanted[1]) and _for_verovio(root, signed, staves)
    one_line, touched = _five_for_one(root) if wanted[2] else ({}, False)
    if touched and not one_line:
        return _prepared_apart(musicxml, said)
    rolls = _cue_rolls(root) if wanted[3] else {}
    odd = _odd_heads(root) if wanted[4] else {}
    changed = changed or bool(signs or one_line or rolls or odd)
    return (ET.tostring(root, encoding="unicode") if changed else musicxml), signs, one_line, rolls, odd


def _wanted_of(root: ET.Element) -> tuple[bool, tuple]:
    """What `_prepared` asks of the file's text, asked of the file as a tree:
    whether it is `_signed`, and which passes it wants."""
    has = {node.tag for node in root.iter()}
    signed = "alter" in has or any(re.match(r"\s*-?[1-9]", n.text or "") for n in root.iter("fifths"))
    return signed, ("measure-repeat" in has,
                    signed or bool(has & {"multiple-rest", "metronome", "measure-repeat"}),
                    "staff-lines" in has, "cue" in has and "tremolo" in has, "notehead" in has)


def _following(made, music: str, most: int, last: str = "") -> str | None:
    """The first bar of the page after the first `most`, whose last one is drawn in `last`:
    asked of the bars after it in turn, which is one question mostly (from the piece's end it was
    one for every bar taken along and every part, 80-106 ms of a stress page in node
    Pyodide on a busy PC).  One inside a multi-bar rest, or of a part after the first, is on no page (0)."""
    drawn = _MEASURE_ID.match(last, last.rfind(' id="m-') + 1)
    at = music.find(drawn.group()) if drawn else -1
    for bar in _BAR_ID.finditer(music, at + 1):
        name = bar.group(1)
        page = made.getPageWithElement(name)
        if page > most:
            return name if page == most + 1 else None
    return None


def _drawn(made, musicxml: str, said: frozenset, most: int | None = None
           ) -> tuple[list[str], frozenset]:
    """The pages, and the signs for several bars that could not be drawn."""
    music, signs, one_line, rolls, odd = _prepared(musicxml, said)
    if not made.loadData(music):
        raise ValueError("The reading could not be drawn.")

    def render_all() -> list[str]:
        count = made.getPageCount()
        drawn = [made.renderToSVG(n) for n in range(1, min(count, most or count) + 1)]
        if most and count > most:
            # A bar inside a multi-bar rest is on no page.
            following = _following(made, music, most, drawn[-1])
            drawn.append(f'<svg><g id="{following}"/></svg>' if following else made.renderToSVG(most + 1))
        return [let_ring_to_bar_end(circled_heads_full_size(hairpins_after_dynamics(svg))) for svg in drawn]

    pages = render_all()
    # A line or a page a person chose that the engraver's own layout did not
    # keep: the same lines again, with theirs (`breaks.held_lines`).
    lined = breaks.held_lines(music, pages)
    if lined is not None:
        made.setOptions({"breaks": "line"})
        if made.loadData(lined):
            music = lined
            pages = render_all()
        else:
            made.loadData(music)
    fewer = without_lines_undrawn(made, music, pages)
    if fewer is not None and made.loadData(fewer):
        pages = render_all()
    # A sign for several bars cut by the end of a line: the lines again, with
    # its bars on one (`breaks.signs_whole`).
    whole = breaks.signs_whole(fewer if fewer is not None else music, pages,
                               [names for _, names, *_ in signs]) if signs else None
    if whole is not None:
        made.setOptions({"breaks": "line"})
        if made.loadData(whole):
            pages = render_all()
        else:
            made.loadData(fewer if fewer is not None else music)
    pages, missed = with_repeat_signs(pages, signs) if signs else (pages, frozenset())
    pages = [off_the_page(svg, one_line) for svg in pages] if one_line else pages
    pages = [with_cue_rolls(svg, rolls) for svg in pages] if rolls else pages
    pages = [with_odd_heads(svg, odd) for svg in pages] if odd else pages
    return ([with_rests_on_every_staff(svg) for svg in pages] if "<staves" in music else pages), missed
